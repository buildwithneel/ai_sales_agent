"""
seed_users.py — Development-only seed helper.
Never seeds default accounts in production or staging environments.
"""
import os
import sys

sys.path.insert(0, ".")

from app.core.config import STRICT_ENVIRONMENTS, get_settings
from app.db.database import SessionLocal
from app.services.auth_service import register_user

SEED_USERS = [
    {
        "email": "admin@vidur.in",
        "password": "admin@2026",
        "full_name": "Vidur Administrator",
        "role": "admin",
    },
    {
        "email": "neel@vidur.in",
        "password": "neelit002",
        "full_name": "Neel Agrawal",
        "role": "admin",
    },
    {
        "email": "megh@vidur.in",
        "password": "meghce099",
        "full_name": "Megh Rana",
        "role": "admin",
    },
    {
        "email": "admin@vidur.ai",
        "password": "Admin@Vidur2024!",
        "full_name": "Vidur Admin",
        "role": "admin",
    },
    {
        "email": "rep@vidur.ai",
        "password": "Rep@Vidur2024!",
        "full_name": "Test Rep",
        "role": "sales_rep",
    },
]


def seed_dev_users() -> int:
    """Seed development-only accounts when running strictly in development mode."""
    env = (os.getenv("ENVIRONMENT") or get_settings().ENVIRONMENT or "development").strip().lower()
    if env in STRICT_ENVIRONMENTS or env == "test":
        return 0

    created_count = 0
    db = SessionLocal()
    try:
        for user in SEED_USERS:
            try:
                profile = register_user(
                    db=db,
                    email=user["email"],
                    password=user["password"],
                    full_name=user["full_name"],
                    role=user["role"],
                    must_change_password=True,
                )
                created_count += 1
                print(f"Created dev seed user: {profile.email} (role={profile.role})")
            except ValueError:
                pass
    finally:
        db.close()
    return created_count


if __name__ == "__main__":
    n = seed_dev_users()
    print(f"Seed complete ({n} created).")
