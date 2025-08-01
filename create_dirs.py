import os

# Create directories if they don't exist
os.makedirs('static', exist_ok=True)
os.makedirs('templates', exist_ok=True)
os.makedirs('static/uploads', exist_ok=True)

print("Directories created successfully!") 