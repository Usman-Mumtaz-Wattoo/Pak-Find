import uuid
from app.db.seed import DEFAULT_ROLES
from app.models.user import Role, User, UserRole


def test_role_instantiation_and_repr():
    """Verify Role model instantiation, attributes, and __repr__ representation."""
    role = Role(id=1, name="buyer", description="Standard shopper account")
    assert role.id == 1
    assert role.name == "buyer"
    assert role.description == "Standard shopper account"
    assert repr(role) == "<Role(id=1, name='buyer')>"


def test_user_instantiation_defaults():
    """Verify User model instantiation with default UUID and initial states."""
    user = User(
        email="Shopper@PakFind.pk",
        hashed_password="secure_hashed_password_123",
        full_name="Fatima Rashid",
    )
    assert isinstance(user.id, uuid.UUID)
    assert user.email == "shopper@pakfind.pk"
    assert user.full_name == "Fatima Rashid"
    assert user.hashed_password == "secure_hashed_password_123"
    assert user.is_email_verified is False
    assert user.account_status == "active"
    assert user.phone_number is None
    assert repr(user) == f"<User(id={user.id}, email='shopper@pakfind.pk', status='active')>"


def test_user_role_many_to_many_relationship():
    """Verify bidirectional Many-to-Many relationship between User and Role."""
    user = User(
        email="merchant@pakfind.pk",
        hashed_password="hashed_pw_xyz",
        full_name="Tariq Mahmood",
    )
    role_buyer = Role(id=1, name="buyer", description="Shopper account")
    role_seller = Role(id=2, name="seller", description="Seller account")

    # Associate roles to user
    user.roles.append(role_buyer)
    user.roles.append(role_seller)

    assert len(user.roles) == 2
    assert role_buyer in user.roles
    assert role_seller in user.roles

    # Bidirectional back-population check
    assert user in role_buyer.users
    assert user in role_seller.users


def test_email_normalization_and_trimming():
    """Verify that email assignments automatically strip leading/trailing spaces and lowercase."""
    user = User(
        email="  CUSTOMER.SUPPORT@PakFind.PK  ",
        hashed_password="pw",
        full_name="Support Desk",
    )
    assert user.email == "customer.support@pakfind.pk"

    # Verify on attribute reassignment
    user.email = "  ANOTHER.USER@Example.COM  "
    assert user.email == "another.user@example.com"


def test_user_role_junction_model():
    """Verify UserRole junction table model and representation."""
    user_id = uuid.uuid4()
    user_role = UserRole(user_id=user_id, role_id=2)
    assert user_role.user_id == user_id
    assert user_role.role_id == 2
    assert repr(user_role) == f"<UserRole(user_id={user_id}, role_id=2)>"


def test_default_seed_roles_configuration():
    """Verify that seed framework defines the required default RBAC roles."""
    role_names = [r["name"] for r in DEFAULT_ROLES]
    assert "buyer" in role_names
    assert "seller" in role_names
    assert "admin" in role_names
    assert len(DEFAULT_ROLES) == 3
