# Deploy del tablero al servidor nuevo (136.80.75.170)

Sigue el mismo patrón que `C:\Proyectos\MIGRACION_SERVIDOR.md` (deploy key
dedicada por repo, venv propio, credenciales fuera de git) más lo nuevo que
necesita este proyecto por ser una app web (no un cron-only): nginx,
certbot, ufw, systemd.

## 0. Antes de arrancar (a mano, por Leandro)

- [ ] Crear el repo `Alltrack-LV/tablero-flujo-caja` en GitHub (vacío).
- [ ] `git remote add origin git@github.com:Alltrack-LV/tablero-flujo-caja.git`
      y `git push -u origin main` desde esta PC (el push a GitHub está
      bloqueado para Claude en esta sesión).
- [ ] DNS: A record `tablero.alltrack.com.ar` -> `136.80.75.170`.
- [ ] Confirmar que el firewall/router de la red donde vive ese server deja
      pasar tráfico entrante en los puertos 80 y 443 (hoy no hay nada
      escuchando ahí, hay que verificarlo).

## 1. Deploy key del repo

Igual que los otros 8 procesos: generar una clave SSH dedicada en el server
nuevo, agregarla como Deploy Key de solo lectura en el repo
`tablero-flujo-caja`, con alias en `~/.ssh/config` (ej. `gh-tablero`).

## 2. Clonar y preparar el entorno

```
mkdir -p /home/alltrack/odoo
cd /home/alltrack/odoo
git clone gh-tablero:Alltrack-LV/tablero-flujo-caja.git tablero
cd tablero
python3 -m venv venv
venv/bin/pip install -r requirements.txt
mkdir -p logs data
```

## 3. Credenciales y config (fuera de git, copiar a mano)

- `config.local.json` (copiar de `config.local.json.example`, mismos
  valores que en la PC local -- no tiene API key).
- `.env` (copiar de `.env.example`):
  - `TABLERO_SECRET_KEY`: generar uno nuevo con
    `python3 -c "import secrets; print(secrets.token_hex(32))"`.
  - `ODOO_API_KEY`: la misma que usan los demás procesos (ver
    `config.local.json` de `fc_to_odoo`/`VEPs_to_odoo` en el server viejo,
    o pedírsela a Leandro).

## 4. Migrar los datos manuales ya cargados

Correr una sola vez (trae lo que hoy está en los JSON del repo a la base):

```
venv/bin/python migrar_json_a_sqlite.py --ciclo 2026-2027
```

## 5. Crear el usuario de login

```
venv/bin/python -c "
import db
from werkzeug.security import generate_password_hash
db.init_db()
db.crear_usuario('leandro', generate_password_hash('<elegir contraseña>'))
"
```

## 6. Corrida manual antes de prender nada automático

```
venv/bin/python tablero_flujo_caja.py
venv/bin/python contabilidad.py
venv/bin/python wsgi.py   # Ctrl+C para cortar, solo para validar que levanta
```

## 7. systemd (la app Flask/waitress)

```
sudo cp deploy/tablero.service /etc/systemd/system/tablero.service
sudo systemctl daemon-reload
sudo systemctl enable --now tablero
sudo systemctl status tablero
curl -I http://127.0.0.1:8000/login   # debe dar 200
```

## 8. nginx + certbot (HTTPS real)

```
sudo apt-get install -y nginx certbot python3-certbot-nginx
sudo cp deploy/nginx_tablero.conf /etc/nginx/sites-available/tablero
sudo ln -s /etc/nginx/sites-available/tablero /etc/nginx/sites-enabled/tablero
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d tablero.alltrack.com.ar   # requiere el DNS ya apuntando
```

## 9. ufw (hoy no hay firewall local activo)

```
sudo apt-get install -y ufw
sudo ufw allow 22
sudo ufw allow 80
sudo ufw allow 443
sudo ufw enable
sudo ufw status
```

## 10. cron del sync con Odoo

Instalar las líneas de `deploy/cron_tablero.txt` con `crontab -e` (revisar
que no se dupliquen con otras líneas ya existentes del server).

## 11. Verificación final

- `https://tablero.alltrack.com.ar/login` carga con candado válido.
- Login funciona, dashboard muestra datos reales.
- Botón "Recalcular ahora" corre sin error.
- `curl http://136.80.75.170:8000` desde afuera del server **falla**
  (confirma que la app no está expuesta directo, solo vía nginx).
- `sudo ufw status` solo lista 22/80/443.
