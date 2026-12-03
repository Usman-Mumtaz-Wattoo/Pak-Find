#!/usr/bin/env bash
# Disposable-database check of the Batch 4 migrations (d6f7a8b9c1d2 .. a9c1d2e3f4a5).
# Run from backend/ with PostgreSQL reachable via psql as user postgres; creates and
# drops its own database. Never point it at a real database.
set -e
DB=pf_migr4
psql -h localhost -U postgres -q -c "DROP DATABASE IF EXISTS $DB;" -c "CREATE DATABASE $DB;" 2>/dev/null
export POSTGRES_DB=$DB
A=${ALEMBIC:-alembic}
q() { psql -h localhost -U postgres -d $DB -At -c "$1"; }
expect() { if [ "$2" != "$3" ]; then echo "FAIL: $1: expected '$3', got '$2'"; exit 1; fi; echo "-- $1: $2"; }
$A upgrade c5e6f7a8b9c1 >/dev/null 2>&1
q "INSERT INTO users (id,email,hashed_password,full_name,is_email_verified,account_status) VALUES
 ('11111111-1111-1111-1111-111111111111','b@x.pk','h','B',false,'active'),('22222222-2222-2222-2222-222222222222','s@x.pk','h','S',false,'active');
INSERT INTO seller_profiles (id,user_id,business_name,slug,city,primary_area,verification_status) VALUES ('33333333-3333-3333-3333-333333333333','22222222-2222-2222-2222-222222222222','S','s','Lahore','G','verified');
INSERT INTO orders (id,order_number,buyer_id,seller_id,status,subtotal_paisa,delivery_fee_paisa,total_amount_paisa,shipping_city,shipping_area,shipping_address,contact_phone,payment_method,payment_status) VALUES
 ('aaaaaaaa-0000-0000-0000-000000000001','PAK-1','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','shipped',1000,0,1000,'L','G','addr','0300','cod','pending'),
 ('aaaaaaaa-0000-0000-0000-000000000002','PAK-2','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','cancelled',1000,0,1000,'L','G','addr','0300','cod','refund_due');
INSERT INTO delivery_otps (id,order_id,code_hash,expires_at,failed_attempts,issued_to_id) VALUES
 (gen_random_uuid(),'aaaaaaaa-0000-0000-0000-000000000001','h',now()+interval '1 day',0,'11111111-1111-1111-1111-111111111111');" >/dev/null
$A upgrade head 2>&1 | grep -c "Running upgrade" | sed 's/^/-- migrations applied: /'
expect "existing users keep session_version 0" "$(q "SELECT string_agg(DISTINCT session_version::text, ',') FROM users")" "0"
expect "active OTP issued at 'shipped' revoked" "$(q "SELECT revoked_reason FROM delivery_otps")" "trigger_changed"
expect "shipped order status unchanged" "$(q "SELECT status FROM orders WHERE order_number='PAK-1'")" "shipped"
expect "users.email still unique after M-8" "$(q "SELECT count(*) FROM pg_index ix JOIN pg_class i ON i.oid=ix.indexrelid WHERE i.relname='ix_users_email' AND ix.indisunique")" "1"
echo "-- legacy refund_due orders needing admin review (no Refund row created): $(q "SELECT string_agg(order_number, ',') FROM orders o WHERE payment_status='refund_due' AND NOT EXISTS (SELECT 1 FROM refunds r WHERE r.order_id=o.id)")"
q "UPDATE orders SET status='out_for_delivery' WHERE order_number='PAK-1';
UPDATE orders SET payment_status='partially_refunded' WHERE order_number='PAK-2';" >/dev/null
$A downgrade c5e6f7a8b9c1 2>&1 | grep -c "Running downgrade" | sed 's/^/-- migrations reverted: /'
expect "downgrade: OTP revoked_at restored" "$(q "SELECT revoked_at IS NULL FROM delivery_otps")" "t"
expect "downgrade: out_for_delivery ->" "$(q "SELECT status FROM orders WHERE order_number='PAK-1'")" "shipped"
expect "downgrade: partially_refunded ->" "$(q "SELECT payment_status FROM orders WHERE order_number='PAK-2'")" "collected"
expect "downgrade: duplicate constraint restored" "$(q "SELECT count(*) FROM pg_constraint WHERE conname='users_email_key'")" "1"
expect "downgrade: new tables gone" "$(q "SELECT count(*) FROM information_schema.tables WHERE table_name IN ('revoked_tokens','refresh_tokens','rate_limit_buckets','audit_logs','product_reports','refunds','commission_adjustments','commission_credit_applications','commission_payment_attachments')")" "0"
$A upgrade head >/dev/null 2>&1
expect "re-upgrade head reached" "$(q 'SELECT count(*) FROM alembic_version')" "1"
psql -h localhost -U postgres -q -c "DROP DATABASE $DB;" 2>/dev/null
