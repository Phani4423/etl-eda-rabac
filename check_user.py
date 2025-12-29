import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')
django.setup()

from django.contrib.auth import get_user_model, authenticate

User = get_user_model()

# Check if user exists
try:
    user = User.objects.get(email='phani@ex.com')
    print(f"User found: ID={user.id}, Username={user.username}, Email={user.email}")
    print(f"Password hash: {user.password[:30]}...")

    # Try to authenticate
    auth_user = authenticate(username=user.username, password='Password@123')
    if auth_user:
        print("Authentication successful!")
    else:
        print("Authentication failed!")

    # Check if password is correct by checking hash
    from django.contrib.auth.hashers import check_password
    if check_password('Password@123', user.password):
        print("Password hash check: CORRECT")
    else:
        print("Password hash check: INCORRECT")

except User.DoesNotExist:
    print("User with email 'phani@ex.com' does not exist")

# List all users
print("\nAll users in database:")
for u in User.objects.all():
    print(f"ID: {u.id}, Username: {u.username}, Email: {u.email}")
