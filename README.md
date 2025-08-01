# Image Scanner

A web application that uses Claude.ai to scan product images and extract information such as product name, expiration date, and quantity. The extracted information is stored in a PostgreSQL database and displayed in a modern web interface.

## Features

- Upload and scan product images
- Extract product name, expiration date, and quantity using Claude.ai
- Store information in PostgreSQL database
- Modern, responsive web interface
- Real-time updates and feedback

## Prerequisites

- Python 3.8 or higher
- PostgreSQL database
- Claude.ai API key

## Setup

1. Clone the repository:
```bash
git clone <repository-url>
cd ImageScanner
```

2. Create and activate a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Create a `.env` file in the project root and add your configuration:
```
CLAUDE_API_KEY=your_claude_api_key_here
DATABASE_URL=postgresql://username:password@localhost:5432/image_scanner
FLASK_ENV=development
FLASK_APP=app.py
```

5. Create the PostgreSQL database:
```bash
createdb image_scanner
```

6. Initialize the database:
```bash
python app.py
```

## Usage

1. Start the Flask development server:
```bash
python app.py
```

2. Open your web browser and navigate to `http://localhost:5000`

3. Upload a product image using the web interface

4. The system will automatically:
   - Extract product information using Claude.ai
   - Store the information in the database
   - Display the results in the web interface

## Project Structure

```
ImageScanner/
├── app.py              # Main Flask application
├── requirements.txt    # Python dependencies
├── static/
│   └── styles.css     # CSS styles
├── templates/
│   └── index.html     # Main HTML template
└── .env               # Environment variables (create this)
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Commit your changes
4. Push to the branch
5. Create a Pull Request

## License

This project is licensed under the MIT License - see the LICENSE file for details. 