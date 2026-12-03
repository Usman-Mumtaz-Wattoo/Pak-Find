#!/usr/bin/env bash
# Disposable-database check of a data-correcting migration. Run from backend/ with
# PostgreSQL reachable via psql as user postgres; creates and drops its own database.
# Never point it at a real database.
set -e
DB=pf_migr
psql -h localhost -U postgres -q -c "DROP DATABASE IF EXISTS $DB;" -c "CREATE DATABASE $DB;"
export POSTGRES_DB=$DB
A=${ALEMBIC:-alembic}
$A upgrade b7c1e2f3a4d5 >/dev/null 2>&1
q() { psql -h localhost -U postgres -d $DB -At -c "$1"; }
q "INSERT INTO users (id,email,hashed_password,full_name,is_email_verified,account_status) VALUES
 ('11111111-1111-1111-1111-111111111111','b@x.pk','h','B',false,'active'),
 ('22222222-2222-2222-2222-222222222222','s@x.pk','h','S',false,'active');
INSERT INTO seller_profiles (id,user_id,business_name,slug,city,primary_area,verification_status) VALUES
 ('33333333-3333-3333-3333-333333333333','22222222-2222-2222-2222-222222222222','S','s','Lahore','G','verified');
INSERT INTO orders (id,order_number,buyer_id,seller_id,status,subtotal_paisa,delivery_fee_paisa,total_amount_paisa,shipping_city,shipping_area,shipping_address,contact_phone) VALUES
 ('aaaaaaaa-0000-0000-0000-000000000001','PAK-1','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','paid',1000,0,1000,'L','G','addr','0300'),
 ('aaaaaaaa-0000-0000-0000-000000000002','PAK-2','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','shipped',2000,0,2000,'L','G','addr','0300'),
 ('aaaaaaaa-0000-0000-0000-000000000003','PAK-3','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','paid',3000,0,3000,'L','G','addr','0300'),
 ('aaaaaaaa-0000-0000-0000-000000000004','PAK-4','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','pending_payment',4000,0,4000,'L','G','addr','0300');
INSERT INTO payment_transactions (id,order_id,user_id,payment_gateway,gateway_transaction_id,amount_paisa,status) VALUES
 (gen_random_uuid(),'aaaaaaaa-0000-0000-0000-000000000001','11111111-1111-1111-1111-111111111111','cod','COD-1',1000,'completed'),
 (gen_random_uuid(),'aaaaaaaa-0000-0000-0000-000000000002','11111111-1111-1111-1111-111111111111','cod','COD-2',2000,'completed'),
 (gen_random_uuid(),'aaaaaaaa-0000-0000-0000-000000000003','11111111-1111-1111-1111-111111111111','jazzcash','MOCK-3',3000,'completed');
INSERT INTO platform_commissions (id,order_id,seller_id,gross_amount_paisa,commission_rate,commission_amount_paisa,net_seller_amount_paisa,status) VALUES
 (gen_random_uuid(),'aaaaaaaa-0000-0000-0000-000000000001','33333333-3333-3333-3333-333333333333',1000,'0.05',50,950,'pending'),
 (gen_random_uuid(),'aaaaaaaa-0000-0000-0000-000000000003','33333333-3333-3333-3333-333333333333',3000,'0.05',150,2850,'pending');" >/dev/null
show() { echo "-- $1"; q "SELECT o.order_number, o.status, $2 FROM orders o ORDER BY 1"; q "SELECT o.order_number, t.payment_gateway, t.status FROM payment_transactions t JOIN orders o ON o.id=t.order_id ORDER BY 1"; q "SELECT o.order_number, c.status FROM platform_commissions c JOIN orders o ON o.id=c.order_id ORDER BY 1"; }
show "before upgrade (b7c1e2f3a4d5)" "''"
$A upgrade head 2>&1 | tail -1
show "after upgrade head" "o.payment_method, o.payment_status"
$A downgrade b7c1e2f3a4d5 2>&1 | tail -1
show "after downgrade" "''"
$A upgrade head 2>&1 | tail -1
echo "-- re-upgrade head: $(q "SELECT version_num FROM alembic_version")"
