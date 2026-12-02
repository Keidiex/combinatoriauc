@echo off
cd /d "%~dp0"
echo Instalando lo necesario (la primera vez tarda un poco)...
py -m pip install -r requirements.txt
echo.
echo Abriendo la aplicacion. Para cerrarla, cierra esta ventana.
py -m streamlit run app.py
pause
