# -*- coding: utf-8 -*-
from odoo import api, fields, models


class AccountJournalGemVault(models.Model):
    _inherit = "account.journal"

    gem_show_in_catalog = fields.Boolean(
        string="Mostrar en Ventas / Catálogo",
        default=False,
        help="Si está activo, esta cuenta aparecerá en el selector de cuentas al cargar comprobantes de pago desde Mis Ventas.",
    )
    gem_auto_iva = fields.Boolean(
        string="Aplica IVA 16% Automático",
        default=False,
        help="Si está activo, al elegir esta cuenta bancaria se aplicará automáticamente el IVA 16% a la venta/factura.",
    )
    gem_catalog_label = fields.Char(
        string="Nombre Corto en Ventas",
        help="Alias opcional más claro para las vendedoras (si se deja vacío se usa el nombre del diario).",
    )


class ResCompanyGemIva(models.Model):
    _inherit = "res.company"

    gem_iva_india_default = fields.Boolean(
        string="Origen India: Con IVA 16% obligatorio",
        default=True,
    )
    gem_iva_inhouse_default = fields.Boolean(
        string="Inventario Propio: Con IVA 16% por default",
        default=True,
    )
    gem_iva_usa_default = fields.Boolean(
        string="Origen USA: Con IVA 16% por default",
        default=False,
    )
    gem_default_iva_tax_id = fields.Many2one(
        "account.tax",
        string="Impuesto IVA 16% (Catálogo)",
        domain="[('type_tax_use', '=', 'sale'), ('company_id', '=', id)]",
    )

    def _get_gem_iva_tax(self):
        self.ensure_one()
        if self.gem_default_iva_tax_id and self.gem_default_iva_tax_id.active:
            return self.gem_default_iva_tax_id
        return self.env["account.tax"].sudo().search([
            ("company_id", "=", self.id),
            ("type_tax_use", "=", "sale"),
            ("amount", "=", 16.0),
            ("active", "=", True),
        ], order="id asc", limit=1)

    def _lot_has_default_iva(self, lot):
        """Return True if this Vault lot carries 16% IVA by default according to company origin rules."""
        self.ensure_one()
        origin = (lot.gem_stone_origin or "").strip().lower()
        tier = (lot.gem_delivery_tier or "immediate").strip().lower()
        if "india" in origin:
            return bool(self.gem_iva_india_default)
        if "usa" in origin or "u.s" in origin or "estados unidos" in origin or "new york" in origin:
            return bool(self.gem_iva_usa_default)
        if tier == "immediate":
            return bool(self.gem_iva_inhouse_default)
        return bool(self.gem_iva_india_default)


class ResConfigSettingsGemIva(models.TransientModel):
    _inherit = "res.config.settings"

    gem_iva_india_default = fields.Boolean(
        related="company_id.gem_iva_india_default",
        readonly=False,
    )
    gem_iva_inhouse_default = fields.Boolean(
        related="company_id.gem_iva_inhouse_default",
        readonly=False,
    )
    gem_iva_usa_default = fields.Boolean(
        related="company_id.gem_iva_usa_default",
        readonly=False,
    )
    gem_default_iva_tax_id = fields.Many2one(
        related="company_id.gem_default_iva_tax_id",
        readonly=False,
    )
