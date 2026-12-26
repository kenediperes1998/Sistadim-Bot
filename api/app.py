# /home/nitesane98/Documents/Sistadim-ERP/api/app.py
from src.main import app

if __name__ == '__main__':
    import uvicorn
    uvicorn.run('src.main:app',host='0.0.0.0',port=8000,reload=False)
