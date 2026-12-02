import os

import pytest
from fastapi.testclient import TestClient

os.environ["MINDPATH_DATABASE_URL"] = "sqlite://"
os.environ["MINDPATH_SECRET_KEY"] = "mindpath-test-secret"
os.environ["MINDPATH_RISK_SCHEDULER_ENABLED"] = "false"

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed_test_data import PASSWORD, seed_test_data  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def isolated_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_test_data(db)
    finally:
        db.close()
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="session")
def client(isolated_database):
    with TestClient(app) as test_client:
        yield test_client


def login_headers(client, email, password=PASSWORD):
    response = client.post("/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin_headers(client):
    return login_headers(client, "admin1@mindpath.test")


@pytest.fixture(scope="session")
def therapist1_headers(client):
    return login_headers(client, "therapist1@mindpath.test")


@pytest.fixture(scope="session")
def therapist2_headers(client):
    return login_headers(client, "therapist2@mindpath.test")


@pytest.fixture(scope="session")
def patient1_headers(client):
    return login_headers(client, "patient1@mindpath.test")


@pytest.fixture(scope="session")
def patient2_headers(client):
    return login_headers(client, "patient2@mindpath.test")
