#!/usr/bin/env bash
# Disposable-database check of the Batch 3 migrations (e1a2b3c4d5e6 .. c5e6f7a8b9c1).
# Run from backend/ with PostgreSQL reachable via psql as user postgres; creates and
# drops its own database. Never point it at a real database.
set -e
DB=pf_migr3
psql -h localhost -U postgres -q -c "DROP DATABASE IF EXISTS $DB;" -c "CREATE DATABASE $DB;" 2>/dev/null
export POSTGRES_DB=$DB
A=${ALEMBIC:-alembic}
q() { psql -h localhost -U postgres -d $DB -At -c "$1"; }
$A upgrade d5e6f7a8b9c0 >/dev/null 2>&1
q "INSERT INTO users (id,email,hashed_password,full_name,is_email_verified,account_status) VALUES
 ('11111111-1111-1111-1111-111111111111','b@x.pk','h','B',false,'active'),('22222222-2222-2222-2222-222222222222','s@x.pk','h','S',false,'active');
INSERT INTO seller_profiles (id,user_id,business_name,slug,city,primary_area,verification_status) VALUES ('33333333-3333-3333-3333-333333333333','22222222-2222-2222-2222-222222222222','S','s','Lahore','G','verified');
INSERT INTO categories (id,name,slug,is_active) VALUES ('44444444-4444-4444-4444-444444444444','C','c',true);
INSERT INTO products (id,seller_id,category_id,title,slug,description,base_price_paisa,has_variants,is_published,is_active) VALUES
 ('55555555-5555-5555-5555-555555555551','33333333-3333-3333-3333-333333333333','44444444-4444-4444-4444-444444444444','Simple','simple','d',1000,false,true,true);
INSERT INTO product_variants (id,product_id,sku,title,price_paisa,stock_quantity,is_active,is_default) VALUES
 (gen_random_uuid(),'55555555-5555-5555-5555-555555555551','DEF-1','Standard',1000,0,true,true);
INSERT INTO orders (id,order_number,buyer_id,seller_id,status,subtotal_paisa,delivery_fee_paisa,total_amount_paisa,shipping_city,shipping_area,shipping_address,contact_phone) VALUES
 ('aaaaaaaa-0000-0000-0000-000000000001','PAK-1','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','delivered',1000,0,1000,'L','G','addr','0300');" >/dev/null
$A upgrade head 2>&1 | grep -c "Running upgrade" | sed 's/^/-- migrations applied: /'
echo "-- inventory notifications: $(q "SELECT count(*) FROM notifications WHERE notification_type='inventory_review'")"
echo "-- pickup enabled by default: $(q "SELECT pickup_enabled FROM seller_profiles")"
echo "-- legacy order fulfilment/confirmations: $(q "SELECT fulfilment_method FROM orders") / $(q "SELECT count(*) FROM delivery_confirmations")"
q "INSERT INTO orders (id,order_number,buyer_id,seller_id,status,subtotal_paisa,delivery_fee_paisa,total_amount_paisa,contact_phone,fulfilment_method) VALUES
 ('aaaaaaaa-0000-0000-0000-000000000002','PAK-2','11111111-1111-1111-1111-111111111111','33333333-3333-3333-3333-333333333333','pending_payment',1000,0,1000,'0300','pickup');" >/dev/null
$A downgrade d5e6f7a8b9c0 2>&1 | grep -c "Running downgrade" | sed 's/^/-- migrations reverted: /'
echo "-- notifications after downgrade: $(q "SELECT count(*) FROM notifications")"
echo "-- pickup order shipping fields after downgrade: '$(q "SELECT shipping_city FROM orders WHERE order_number='PAK-2'")'"
$A upgrade head >/dev/null 2>&1 && echo "-- re-upgrade head: $(q 'SELECT version_num FROM alembic_version')"
