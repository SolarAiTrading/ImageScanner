from flask import Flask, request, jsonify, render_template, url_for, send_file, redirect, flash
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from datetime import datetime
import os
from dotenv import load_dotenv
from anthropic import Anthropic
from PIL import Image
import io
import json
import base64
import uuid
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import re

# Load environment variables
load_dotenv()

# Check if API key is set
api_key = os.getenv('CLAUDE_API_KEY')
if not api_key:
    raise ValueError("CLAUDE_API_KEY environment variable is not set")

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'your-secret-key-here')  # Change this in production
CORS(app)

# Configure PostgreSQL database
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# Initialize Claude client
client = Anthropic(api_key=api_key)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_admin = db.Column(db.Boolean, default=False)
    products = db.relationship('Product', backref='user', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @staticmethod
    def validate_email(email):
        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        return re.match(pattern, email) is not None

    @staticmethod
    def validate_password(password):
        if len(password) < 8:
            return False, "Password must be at least 8 characters long"
        if not re.search(r'[A-Z]', password):
            return False, "Password must contain at least one uppercase letter"
        if not re.search(r'[a-z]', password):
            return False, "Password must contain at least one lowercase letter"
        if not re.search(r'\d', password):
            return False, "Password must contain at least one number"
        return True, "Password is valid"

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_name = db.Column(db.String(200), nullable=False)
    expiration_date = db.Column(db.Date, nullable=True)
    quantity = db.Column(db.String(50), nullable=True)
    image_data = db.Column(db.LargeBinary, nullable=True)
    image_mime_type = db.Column(db.String(50), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'product_name': self.product_name,
            'expiration_date': self.expiration_date.strftime('%m/%d/%Y') if self.expiration_date else None,
            'quantity': self.quantity,
            'image_url': url_for('get_image', product_id=self.id) if self.image_data else None,
            'created_at': self.created_at.isoformat(),
            'user_id': self.user_id
        }

def save_image_to_db(file):
    """Process image and return image data and mime type"""
    if not file:
        raise ValueError("No file provided")
    
    try:
        # Read image file
        image_data = file.read()
        
        # Process image with PIL
        img = Image.open(io.BytesIO(image_data))
        
        # Convert to RGB if necessary
        if img.mode in ('RGBA', 'LA'):
            background = Image.new('RGB', img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[-1])
            img = background
        
        # Resize if too large
        max_size = (800, 800)
        img.thumbnail(max_size, Image.Resampling.LANCZOS)
        
        # Save processed image to bytes
        img_byte_arr = io.BytesIO()
        img.save(img_byte_arr, format='JPEG', quality=85, optimize=True)
        img_byte_arr = img_byte_arr.getvalue()
        
        return img_byte_arr, 'image/jpeg'
        
    except Exception as e:
        raise ValueError(f"Failed to process image: {str(e)}")

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        try:
            data = request.get_json()
            email = data.get('email')
            password = data.get('password')
            name = data.get('name')

            if not all([email, password, name]):
                return jsonify({'error': 'All fields are required'}), 400

            if not User.validate_email(email):
                return jsonify({'error': 'Invalid email format'}), 400

            if User.query.filter_by(email=email).first():
                return jsonify({'error': 'Email already registered'}), 400

            is_valid, msg = User.validate_password(password)
            if not is_valid:
                return jsonify({'error': msg}), 400

            user = User(email=email, name=name)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()

            return jsonify({'message': 'Registration successful'}), 201

        except Exception as e:
            db.session.rollback()
            return jsonify({'error': str(e)}), 500

    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        try:
            data = request.get_json()
            email = data.get('email')
            password = data.get('password')

            user = User.query.filter_by(email=email).first()
            if user and user.check_password(password):
                login_user(user)
                return jsonify({'message': 'Login successful'}), 200
            else:
                return jsonify({'error': 'Invalid email or password'}), 401

        except Exception as e:
            return jsonify({'error': str(e)}), 500

    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return jsonify({'message': 'Logout successful'}), 200

@app.route('/')
@login_required
def index():
    return render_template('index.html')

@app.route('/api/scan', methods=['POST'])
@login_required
def scan_image():
    try:
        if 'image' not in request.files:
            return jsonify({'error': 'No image provided'}), 400
        
        image_file = request.files['image']
        if not image_file.filename:
            return jsonify({'error': 'No selected file'}), 400
        
        # Process and save image
        try:
            image_data, mime_type = save_image_to_db(image_file)
            print("Image processed successfully")
        except Exception as e:
            print(f"Error processing image: {str(e)}")
            return jsonify({'error': f'Failed to process image: {str(e)}'}), 500
        
        # Create a copy of the file in memory for Claude
        image_file.seek(0)  # Reset file pointer
        image_bytes = image_file.read()
        image = Image.open(io.BytesIO(image_bytes))
        
        # Convert image to base64 for Claude
        buffered = io.BytesIO()
        image.save(buffered, format="PNG")
        img_base64 = base64.b64encode(buffered.getvalue()).decode()
        
        # Get response from Claude
        try:
            message = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=1000,
                messages=[{
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": """Please analyze this image and extract the following information with high accuracy:

                            1. Product Name (Look for the main product name/brand name, typically the most prominent text on the package)
                            2. Expiration Date (in MM/DD/YYYY format)
                            3. Quantity

                            Please provide the information in a structured JSON format with these exact keys:
                            {
                                "product_name": "Full Product Name as shown on package",
                                "expiration_date": "MM/DD/YYYY",
                                "quantity": "Quantity with units"
                            }

                            Be very precise with the product name extraction. Include the brand name and product variant if visible."""
                        },
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": img_base64
                            }
                        }
                    ]
                }]
            )
            
            # Parse the response text
            response_text = message.content[0].text
            print("Claude's response:", response_text)
            
            try:
                # Extract JSON block from the response
                json_start = response_text.find('{')
                json_end = response_text.rfind('}') + 1
                if json_start != -1 and json_end != -1:
                    json_str = response_text[json_start:json_end]
                    result = json.loads(json_str)
                    print("Extracted product info:", result)
                else:
                    raise json.JSONDecodeError("No JSON found", response_text, 0)
                    
            except json.JSONDecodeError:
                print("Failed to parse JSON, falling back to text parsing")
                result = {
                    'product_name': 'Unknown',
                    'expiration_date': None,
                    'quantity': 'Unknown'
                }
                
                # Basic text parsing if JSON fails
                lines = response_text.split('\n')
                for line in lines:
                    if 'Product Name' in line or 'product_name' in line:
                        if ':' in line:
                            result['product_name'] = line.split(':')[-1].strip().strip('"').strip()
                        elif '"' in line:
                            result['product_name'] = line.split('"')[3].strip()
                        print("Extracted product name:", result['product_name'])
                    elif 'Expiration Date' in line or 'expiration_date' in line:
                        if ':' in line:
                            date_str = line.split(':')[-1].strip().strip('"').strip()
                        elif '"' in line:
                            date_str = line.split('"')[3].strip()
                        try:
                            datetime.strptime(date_str, '%m/%d/%Y')
                            result['expiration_date'] = date_str
                            print("Extracted date:", date_str)
                        except ValueError:
                            print("Invalid date format:", date_str)
                    elif 'Quantity' in line or 'quantity' in line:
                        if ':' in line:
                            result['quantity'] = line.split(':')[-1].strip().strip('"').strip()
                        elif '"' in line:
                            result['quantity'] = line.split('"')[3].strip()
                        print("Extracted quantity:", result['quantity'])
            
            # Save to database
            try:
                if not result.get('product_name') or result.get('product_name') == 'Unknown':
                    print("Warning: No product name extracted")
                else:
                    print("Valid product name found:", result.get('product_name'))
                
                product = Product(
                    product_name=result.get('product_name', 'Unknown'),
                    expiration_date=datetime.strptime(result.get('expiration_date', ''), '%m/%d/%Y').date() if result.get('expiration_date') else None,
                    quantity=result.get('quantity', 'Unknown'),
                    image_data=image_data,
                    image_mime_type=mime_type,
                    user_id=current_user.id  # Add this line
                )
                db.session.add(product)
                db.session.commit()
                print("Saved to database:", product.to_dict())
                
                return jsonify(product.to_dict()), 200
                
            except Exception as e:
                db.session.rollback()
                return jsonify({'error': f'Database error: {str(e)}'}), 500
            
        except Exception as e:
            return jsonify({'error': f'Claude API error: {str(e)}'}), 500
            
    except Exception as e:
        return jsonify({'error': f'Server error: {str(e)}'}), 500

@app.route('/api/products', methods=['GET'])
@login_required
def get_products():
    try:
        # Only get products for the current user
        products = Product.query.filter_by(user_id=current_user.id).order_by(Product.created_at.desc()).all()
        return jsonify([product.to_dict() for product in products])
    except Exception as e:
        return jsonify({'error': f'Failed to fetch products: {str(e)}'}), 500

@app.route('/api/images/<int:product_id>')
@login_required
def get_image(product_id):
    try:
        product = Product.query.get_or_404(product_id)
        # Check if the product belongs to the current user
        if product.user_id != current_user.id:
            return jsonify({'error': 'Unauthorized'}), 403
            
        if not product.image_data:
            return jsonify({'error': 'No image found'}), 404
            
        return send_file(
            io.BytesIO(product.image_data),
            mimetype=product.image_mime_type,
            download_name=f"product_{product_id}.jpg"
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True) 