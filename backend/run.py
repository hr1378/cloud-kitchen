from app import create_app

app = create_app()

if __name__ == "__main__":
    # The development entry point must never expose Werkzeug's interactive
    # debugger. Production containers use Gunicorn via wsgi:app.
    app.run(host="0.0.0.0", port=8000, debug=False)
