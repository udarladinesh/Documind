"""Authentication service for registration, login, and user lookup."""

from datetime import datetime, timezone

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.models.user import UserInDB, normalize_email
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.utils.security import create_access_token, hash_password, verify_password

USERS_COLLECTION = "users"


class EmailAlreadyExistsError(Exception):
    """Raised when registering with an email that is already in use."""


class InvalidCredentialsError(Exception):
    """Raised when login credentials do not match a valid user."""


def to_user_response(user: UserInDB) -> UserResponse:
    """Convert an internal UserInDB model to a safe public UserResponse."""
    return UserResponse(
        id=user.id,
        name=user.name,
        email=user.email,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


async def register_user(db: AsyncDatabase, payload: RegisterRequest) -> UserResponse:
    """Register a new user with an Argon2-hashed password."""
    users = db[USERS_COLLECTION]
    normalized_email = normalize_email(str(payload.email))

    existing_user = await users.find_one({"email": normalized_email})
    if existing_user is not None:
        raise EmailAlreadyExistsError("An account with this email already exists.")

    now = datetime.now(timezone.utc)
    document = {
        "name": payload.name.strip(),
        "email": normalized_email,
        "hashed_password": hash_password(payload.password),
        "created_at": now,
        "updated_at": now,
    }

    try:
        result = await users.insert_one(document)
    except DuplicateKeyError as exc:
        raise EmailAlreadyExistsError(
            "An account with this email already exists."
        ) from exc

    saved_document = {**document, "_id": result.inserted_id}
    return to_user_response(UserInDB.from_mongo(saved_document))


async def authenticate_user(db: AsyncDatabase, payload: LoginRequest) -> TokenResponse:
    """Authenticate user credentials and issue a signed JWT access token."""
    users = db[USERS_COLLECTION]
    normalized_email = normalize_email(str(payload.email))

    user_doc = await users.find_one({"email": normalized_email})
    if user_doc is None or not verify_password(
        payload.password, user_doc.get("hashed_password", "")
    ):
        raise InvalidCredentialsError("Invalid email or password.")

    access_token = create_access_token(subject=str(user_doc["_id"]))
    return TokenResponse(access_token=access_token, token_type="bearer")


async def get_user_by_id(db: AsyncDatabase, user_id: str) -> UserResponse | None:
    """Retrieve a user's safe profile by string ObjectId."""
    if not ObjectId.is_valid(user_id):
        return None

    user_doc = await db[USERS_COLLECTION].find_one({"_id": ObjectId(user_id)})
    if user_doc is None:
        return None

    return to_user_response(UserInDB.from_mongo(user_doc))
