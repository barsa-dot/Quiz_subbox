from fastapi import FastAPI

from backend.quizbox.canteen import router

app = FastAPI(title="Midnight Canteen API")
app.include_router(router)
