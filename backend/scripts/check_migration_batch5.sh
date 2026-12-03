#!/usr/bin/env bash
# Disposable-database check of migration b1d2e3f4a5b6 (search vector, bargaining
# minimum, open-session uniqueness, reviews) with legacy rows. Creates and drops its
# own database; never point it at a real database.
set -e
DB=pf_migr5
psql -h localhost -U postgres -q -c "DROP DATABASE IF EXISTS $DB;" -c "CREATE DATABASE $DB;" 2>/dev/null
export POSTGRES_DB=$DB
A=${ALEMBIC:-alembic}
q() { psql -h localhost -U postgres -d $DB -At -c "$1"; }
expect() { if [ "$2" != "$3" ]; then echo "FAIL: $1: expected '$3', got '$2'"; exit 1; fi; echo "-- $1: $2"; }
$A upgrade a9c1d2e3f4a5 >/dev/null 2>&1
q "INSERT INTO users (id,email,hashed_password,full_name,is_email_verified,account_status) VALUES
 ('11111111-1111-1111-1111-111111111111','b@x.pk','h','B',false,'active'),('22222222-2222-2222-2222-222222222222','s@x.pk','h','S',false,'active');
INSERT INTO seller_profiles (id,user_id,business_name,slug,city,primary_area,verification_status) VALUES ('33333333-3333-3333-3333-333333333333','22222222-2222-2222-2222-222222222222','S','s','Lahore','G','verified');
INSERT INTO categories (id,name,slug,is_active) VALUES ('44444444-4444-4444-4444-444444444444','C','c',true);
INSERT INTO products (id,seller_id,category_id,title,slug,description,base_price_paisa,has_variants,is_published,is_active) VALUES
 ('55555555-5555-5555-5555-555555555551','33333333-3333-3333-3333-333333333333','44444444-4444-4444-4444-444444444444','Embroidered Lawn','lawn','Summer suit',1000,false,true,true);
INSERT INTO product_variants (id,product_id,sku,title,price_paisa,stock_quantity,is_active,is_default) VALUES
 ('66666666-6666-6666-6666-666666666661','55555555-5555-5555-5555-555555555551','DEF-1','Standard',1000,1,true,true);
INSERT INTO bargain_sessions (id,product_id,variant_id,buyer_id,seller_id,status,original_price_paisa,expires_at,created_at) VALUES
 ('77777777-0000-0000-0000-000000000001','55555555-5555-5555-5555-555555555551','66666666-6666-6666-6666-666666666661','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','pending',1000,now()-interval '1 hour',now()-interval '2 days'),
 ('77777777-0000-0000-0000-000000000002','55555555-5555-5555-5555-555555555551','66666666-6666-6666-6666-666666666661','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','pending',1000,now()+interval '5 hours',now()-interval '3 hours'),
 ('77777777-0000-0000-0000-000000000003','55555555-5555-5555-5555-555555555551','66666666-6666-6666-6666-666666666661','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','countered',1000,now()+interval '20 hours',now()-interval '1 hour');" >/dev/null
$A upgrade head 2>&1 | grep -c "Running upgrade" | sed 's/^/-- migrations applied: /'
expect "existing product searchable" "$(q "SELECT count(*) FROM products WHERE search_vector @@ to_tsquery('simple','lawn:*')")" "1"
expect "bargaining enabled by default" "$(q "SELECT bargaining_enabled FROM products")" "t"
expect "stale session expired" "$(q "SELECT status FROM bargain_sessions WHERE id='77777777-0000-0000-0000-000000000001'")" "expired"
expect "older duplicate open session expired" "$(q "SELECT status FROM bargain_sessions WHERE id='77777777-0000-0000-0000-000000000002'")" "expired"
expect "newest open session kept" "$(q "SELECT status FROM bargain_sessions WHERE id='77777777-0000-0000-0000-000000000003'")" "countered"
expect "old english index replaced" "$(q "SELECT count(*) FROM pg_indexes WHERE indexname='ix_products_fts_gin'")" "0"
$A downgrade a9c1d2e3f4a5 2>&1 | grep -c "Running downgrade" | sed 's/^/-- migrations reverted: /'
expect "downgrade: old index restored" "$(q "SELECT count(*) FROM pg_indexes WHERE indexname='ix_products_fts_gin'")" "1"
expect "downgrade: review tables gone" "$(q "SELECT count(*) FROM information_schema.tables WHERE table_name IN ('product_reviews','review_reports')")" "0"
$A upgrade head >/dev/null 2>&1
expect "re-upgrade head" "$(q 'SELECT version_num FROM alembic_version')" "$($A heads 2>/dev/null | awk '{print $1}')"
psql -h localhost -U postgres -q -c "DROP DATABASE $DB;" 2>/dev/null
