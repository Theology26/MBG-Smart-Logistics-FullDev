@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1
set "ROOT=%~dp0"
cd /d "%ROOT%"

color 0B
echo.
echo ============================================================
echo   MBG Smart Logistics - Service Launcher
echo ============================================================
echo   Root: %ROOT%
echo   Ports: OSRM 5000 ^| AI 9000 ^| API 8080 ^| Web 8000 ^| Vite 5173
echo ------------------------------------------------------------
echo   MySQL: Start Laragon (or local MySQL) before the Golang API.
echo   OSRM:  Run scripts\setup_osrm.ps1 once if map data is missing.
echo ============================================================
echo.

where docker >nul 2>&1
if errorlevel 1 (
  color 0C
  echo [WARN] Docker not found in PATH. OSRM and AI containers will not start.
  color 0B
)

set "DC=docker compose"
docker compose version >nul 2>&1
if errorlevel 1 set "DC=docker-compose"

echo [1/6] OSRM routing engine (Docker)...
start "MBG OSRM (Docker)" cmd /k "cd /d "%ROOT%" && title MBG OSRM ^(port 5000^) && color 0E && echo Starting OSRM... && %DC% up --remove-orphans osrm"

echo [2/6] AI microservice - FastAPI (Docker)...
start "MBG AI Services" cmd /k "cd /d "%ROOT%" && title MBG AI Services ^(port 9000^) && color 0D && echo Starting AI services... && %DC% up ai-services"

echo [3/6] Golang backend API...
start "MBG Golang Backend" cmd /k "cd /d "%ROOT%backend-golang" && title MBG Golang Backend ^(port 8080^) && color 0A && go run ./cmd/server/main.go"

echo [4/6] Laravel web server...
start "MBG Laravel Server" cmd /k "cd /d "%ROOT%frontend-web" && title MBG Laravel ^(port 8000^) && color 09 && php artisan serve --port=8000"

echo [5/6] Vite dev server (Vue dashboard)...
start "MBG Vite Frontend" cmd /k "cd /d "%ROOT%frontend-web" && title MBG Vite Frontend && color 03 && npm run dev"

echo [6/6] Expo Metro (mobile app)...
start "MBG Expo Mobile App" cmd /k "cd /d "%ROOT%mobile-app" && title MBG Expo ^(Metro^) && color 05 && npm start"

color 07
echo.
echo ============================================================
echo   All service windows launched. Check each terminal for errors.
echo   Optional: %DC% up -d osrm ai-services  (detached, no extra windows)
echo ============================================================
pause
