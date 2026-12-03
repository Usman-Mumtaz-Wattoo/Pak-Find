#!/usr/bin/env bash
# Disposable-database check of a data-correcting migration. Run from backend/ with
# PostgreSQL reachable via psql as user postgres; creates and drops its own database.
# Never point it at a real database.
set -e
DB=pf_migr2
psql -h localhost -U postgres -q -c "DROP DATABASE IF EXISTS $DB;" -c "CREATE DATABASE $DB;" 2>/dev/null
export POSTGRES_DB=$DB
A=${ALEMBIC:-alembic}
q() { psql -h localhost -U postgres -d $DB -At -c "$1"; }
$A upgrade c3d4e5f6a7b8 >/dev/null 2>&1
q "INSERT INTO users (id,email,hashed_password,full_name,is_email_verified,account_status) VALUES
 ('11111111-1111-1111-1111-111111111111','b@x.pk','h','B',false,'active'),('22222222-2222-2222-2222-222222222222','s@x.pk','h','S',false,'active');
INSERT INTO seller_profiles (id,user_id,business_name,slug,city,primary_area,verification_status) VALUES ('33333333-3333-3333-3333-333333333333','22222222-2222-2222-2222-222222222222','S','s','Lahore','G','verified');
INSERT INTO categories (id,name,slug,is_active) VALUES ('44444444-4444-4444-4444-444444444444','C','c',true);
INSERT INTO products (id,seller_id,category_id,title,slug,description,base_price_paisa,has_variants,is_published,is_active) VALUES
 ('55555555-5555-5555-5555-555555555551','33333333-3333-3333-3333-333333333333','44444444-4444-4444-4444-444444444444','Simple','simple','d',1000,false,true,true),
 ('55555555-5555-5555-5555-555555555552','33333333-3333-3333-3333-333333333333','44444444-4444-4444-4444-444444444444','Sized','sized','d',2000,true,true,true);
INSERT INTO product_variants (id,product_id,sku,title,price_paisa,stock_quantity,is_active) VALUES ('66666666-6666-6666-6666-666666666666','55555555-5555-5555-5555-555555555552','SZ-M','M',2000,4,true);
INSERT INTO cart_items (id,user_id,product_id,quantity) VALUES (gen_random_uuid(),'11111111-1111-1111-1111-111111111111','55555555-5555-5555-5555-555555555551',1);" >/dev/null
$A upgrade head 2>&1 | tail -1
echo "-- after upgrade: variants"; q "SELECT p.title, v.sku, v.stock_quantity, v.price_paisa, v.is_default FROM product_variants v JOIN products p ON p.id=v.product_id ORDER BY 1"
echo "-- cart variant linked: $(q "SELECT count(*) FROM cart_items WHERE variant_id IS NOT NULL")"
$A downgrade c3d4e5f6a7b8 2>&1 | tail -1
echo "-- after downgrade: variants"; q "SELECT p.title, v.sku FROM product_variants v JOIN products p ON p.id=v.product_id ORDER BY 1"
echo "-- cart variant linked: $(q "SELECT count(*) FROM cart_items WHERE variant_id IS NOT NULL")"
$A upgrade head 2>&1 | tail -1
echo "-- head: $(q 'SELECT version_num FROM alembic_version')"
# clean db full chain
psql -h localhost -U postgres -q -c "DROP DATABASE IF EXISTS pf_clean;" -c "CREATE DATABASE pf_clean;" 2>/dev/null
export POSTGRES_DB=pf_clean
$A upgrade head >/dev/null 2>&1 && echo "-- clean upgrade head OK: $(psql -h localhost -U postgres -d pf_clean -At -c 'SELECT version_num FROM alembic_version')"
$A downgrade base >/dev/null 2>&1 && echo "-- clean downgrade base OK"
$A upgrade head >/dev/null 2>&1 && echo "-- clean re-upgrade OK"
$A check 2>&1 | grep -E "Detected" | grep -v "unique constraint\|ix_products_fts_gin" || echo "-- alembic check: no drift beyond pre-existing M-8 duplicates"
