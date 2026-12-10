import asyncio
import getpass

from sqlalchemy import select

from app.database import SessionLocal
from app.models import AuditLog, User
from app.security import hash_password


async def create_admin() -> None:
    email = input("Administrator email: ").strip().lower()
    password = getpass.getpass("Administrator password (12+ characters): ")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters")

    async with SessionLocal() as db:
        if await db.scalar(select(User.id).where(User.email == email)):
            raise SystemExit("That email already has an account")
        user = User(email=email, password_hash=hash_password(password), is_admin=True)
        db.add(user)
        await db.flush()
        db.add(AuditLog(actor_id=user.id, action="admin.bootstrap"))
        await db.commit()
    print("Administrator account created.")


if __name__ == "__main__":
    asyncio.run(create_admin())
