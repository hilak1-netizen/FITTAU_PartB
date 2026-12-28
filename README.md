# FITTAU Fitness Management System

FITTAU is a Flask web application for managing gym members, memberships, class
registrations, trainers, and manager operations. It uses a MySQL database
initialized with `01_setup.sql`.

## Tech stack

- Python, Flask, and Jinja2
- MySQL with `mysql-connector-python`
- HTML and CSS
- Gunicorn for PaaS deployment

## Configuration

Set these environment variables before starting the application:

| Variable | Description |
| --- | --- |
| `DB_HOST` | MySQL server hostname |
| `DB_PORT` | MySQL server port (defaults to `3306`) |
| `DB_USER` | MySQL username |
| `DB_PASSWORD` | MySQL password |
| `DB_NAME` | Database/schema name (defaults to `FITTAU_PartB`) |
| `FLASK_SECRET_KEY` | Secret key used to secure Flask sessions |

Do not commit credentials or secret keys. Configure them in your local
environment or your PaaS provider's environment settings.

## Run locally

1. Install Python and MySQL, then create and populate the database by running
   `01_setup.sql` in MySQL.
2. From the project directory, create and activate a virtual environment and
   install dependencies:

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

3. Set the required environment variables in the terminal. For example, in
   PowerShell:

   ```powershell
   $env:DB_HOST = "localhost"
   $env:DB_PORT = "3306"
   $env:DB_USER = "your_mysql_user"
   $env:DB_PASSWORD = "your_mysql_password"
   $env:DB_NAME = "FITTAU_PartB"
   ```

   Set `FLASK_SECRET_KEY` to a long, randomly generated value (for example,
   generate one with `python -c "import secrets; print(secrets.token_hex(32))"`
   and assign the output in PowerShell).

4. Start the development server:

   ```powershell
   python app.py
   ```

   Open `http://127.0.0.1:5000`.

## Member and manager features

- **Members:** sign up and log in; view membership and class information; sign
  the health declaration; purchase a membership; register for and cancel
  sessions.
- **Managers:** review and approve members; manage trainers and certifications;
  manage special class types and membership pricing; schedule sessions and
  change their assigned trainer.

## PaaS deployment

Configure the environment variables above in the hosting provider and use this
start command:

```sh
gunicorn app:app
```
