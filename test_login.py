import requests
import json

# Test login API
url = 'http://127.0.0.1:8000/api/login/'
data = {
    'email': 'phani@ex.com',
    'password': 'Password@123'
}

print(f"Testing login with: {data}")
response = requests.post(url, json=data)

print(f"Status Code: {response.status_code}")
print(f"Response: {response.text}")

if response.status_code == 201:
    print("Login successful!")
else:
    print("Login failed!")
