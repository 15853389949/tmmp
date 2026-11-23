"""pytest fixtures：内存数据库 + 16 测点种子数据。"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Point


@pytest.fixture
def test_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def seeded_points(test_db):
    points = []
    for i in range(1, 17):
        p = Point(
            point_no=f"T{i:02d}",
            floor="机房" if i > 14 else f"{i}F",
            location=f"位置{i}",
            point_type="water" if i > 14 else "spatial",
            created_by="test",
        )
        test_db.add(p)
        points.append(p)
    test_db.commit()
    return points
