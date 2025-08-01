from flask import Flask, request, jsonify, render_template, url_for, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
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

# Load environment variables
load_dotenv()

# Check if API key is set
api_key = os.getenv('CLAUDE_API_KEY')
if not api_key:
    raise ValueError("CLAUDE_API_KEY environment variable is not set")

app = Flask(__name__)
CORS(app)

# Configure PostgreSQL database
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size

db = SQLAlchemy(app)

# Initialize Claude client
client = Anthropic(api_key=api_key)

# Error handler for all exceptions
@app.errorhandler(Exception)
def handle_error(error):
    print(f"Error occurred: {str(error)}")
    return jsonify({'error': str(error)}), 500

# Database Model
class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_name = db.Column(db.String(200), nullable=False)
    expiration_date = db.Column(db.Date, nullable=True)
    quantity = db.Column(db.String(50), nullable=True)
    image_data = db.Column(db.LargeBinary, nullable=True)  # Store image as binary
    image_mime_type = db.Column(db.String(50), nullable=True)  # Store image MIME type
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'product_name': self.product_name,
            'expiration_date': self.expiration_date.strftime('%m/%d/%Y') if self.expiration_date else None,
            'quantity': self.quantity,
            'image_url': url_for('get_image', product_id=self.id) if self.image_data else None,
            'created_at': self.created_at.isoformat()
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

@app.route('/api/images/<int:product_id>')
def get_image(product_id):
    try:
        print(f"Fetching image for product ID: {product_id}")
        product = Product.query.get_or_404(product_id)
        if not product.image_data:
            print(f"No image data found for product ID: {product_id}")
            return jsonify({'error': 'No image found'}), 404
            
        print(f"Serving image for product ID: {product_id}, MIME type: {product.image_mime_type}")
        return send_file(
            io.BytesIO(product.image_data),
            mimetype=product.image_mime_type,
            download_name=f"product_{product_id}.jpg"
        )
    except Exception as e:
        print(f"Error serving image for product ID {product_id}: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/scan', methods=['POST'])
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
                    image_mime_type=mime_type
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
def get_products():
    try:
        products = Product.query.order_by(Product.created_at.desc()).all()
        return jsonify([product.to_dict() for product in products])
    except Exception as e:
        return jsonify({'error': f'Failed to fetch products: {str(e)}'}), 500

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True) 