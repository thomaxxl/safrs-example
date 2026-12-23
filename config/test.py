from config.base import *
DEBUG = TESTING = True
DB_NAME = "safrs_test"
DB_USER = "postgres"
DB_PWD = ""
SQLALCHEMY_DATABASE_URI = f"postgresql+psycopg2://{DB_USER}@{DB_HOST}/{DB_NAME}"
