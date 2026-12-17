# CORPDIAM · Odoo 19 Enterprise Custom Addons (`Odoo19v`)

Repositorio oficial de módulos custom de Odoo 19 Enterprise para CORPDIAM / DIDIAMANT / BORNMINE / Taller.

## Estrategia de Ramas y Entornos

| Rama | Entorno | URL | Descripción |
|------|---------|-----|-------------|
| `main` | Producción (`odoo-main`) | Producción | Solo código aprobado y promovido desde `staging`. **No hacer push directo.** |
| `staging` | Staging (`odoo-staging`) | `https://corpdiam-staging.2-25-239-160.sslip.io` | Integración y pruebas internas antes de pasar a Producción. |
| `wsp` | Desarrollo WSP (`odoo-wsp`) | `https://corpdiam-wsp.2-25-239-160.sslip.io` | Rama exclusiva del equipo WSP (Jhuliana, Matías, etc.). |

## Flujo de Trabajo para WSP
1. Clonar el repositorio y cambiarse a la rama `wsp`:
   ```bash
   git clone https://github.com/josevaldezromo/Odoo19v.git
   cd Odoo19v
   git checkout wsp
   ```
2. Crear o editar módulos `corpdiam_*` (o nuevos módulos WSP) en la raíz del repositorio.
3. Hacer commit y `git push origin wsp`.
4. Sincronizar el entorno `odoo-wsp` en el servidor (o abrir Pull Request hacia `staging` cuando esté listo para revisión).
