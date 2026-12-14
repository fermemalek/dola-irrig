@echo off
title Dola Irrig - Lancement
echo ===================================================
echo   Lancement du Tableau de Bord Dola Irrig...
echo ===================================================
echo.
streamlit run app.py
if %ERRORLEVEL% neq 0 (
    echo.
    echo Une erreur s'est produite lors du lancement.
    echo Assurez-vous que Streamlit et les dépendances sont bien installés.
    pause
)
