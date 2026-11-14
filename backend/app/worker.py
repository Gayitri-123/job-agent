"""Standalone worker: `python -m app.worker` (run N of these alongside API nodes with RUN_WORKER=false)."""
from .db import Base, engine
from .services.worker import loop

if __name__ == "__main__":
    Base.metadata.create_all(engine)
    loop()
