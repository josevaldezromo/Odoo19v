# -*- coding: utf-8 -*-
{
    "name": "CorpDiam - App Compras Pro (Estilo Vault)",
    "version": "19.0.4.0.0",
    "category": "Purchases",
    "summary": "App independiente de Compras estilo Vault con sidebar lateral, Pipeline, Cola de Surtido, Holds por pieza, Lotes Masivos, Guías & IVA Indirecto, Memo, RMA y Proveedores.",
    "author": "Raymundo Valdez",
    "license": "LGPL-3",
    "depends": [
        "corpdiam_gem_vault",
        "corpdiam_logistics",
        "purchase_stock",
        "account",
    ],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/purchases_data.xml",
        "data/supplier_batch_data.xml",
        "views/vendor_memo_views.xml",
        "views/vendor_return_views.xml",
        "views/supplier_batch_views.xml",
        "views/menu_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "corpdiam_gem_purchases/static/src/compras_app/compras_app.scss",
            "corpdiam_gem_purchases/static/src/compras_app/compras_app.js",
            "corpdiam_gem_purchases/static/src/compras_app/compras_app.xml",
        ],
        "web.assets_web_dark": [
            "corpdiam_gem_purchases/static/src/compras_app/compras_app.dark.scss",
        ],
    },
    "installable": True,
    "application": True,
}
