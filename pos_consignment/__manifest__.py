{
    'name': 'POS Consignment & Live Sales',
    'version': '18.0.1.0.0',
    'summary': 'Manajemen Konsinyasi, Live Streaming, dan Dashboard Payout',
    'description': """
        Modul khusus untuk mengelola barang titipan (Konsinyasi).
        Dilengkapi dengan fitur Sesi Live (Gudang Virtual) untuk mencegah double-selling di POS dan Website,
        serta manajemen Payout untuk Penitip Barang.
    """,
    'category': 'Sales/Point of Sale',
    'author': 'MH',
    'depends': [
        'base', 
        'mail', 
        'product', 
        'stock', 
        'point_of_sale', 
        'website_sale',
        'web'
    ],
    'data': [
        'security/ir.model.access.csv',
        'data/sequence.xml',
        'data/stock_data.xml',
        'views/menu_views.xml',
        'views/consignment_intake_views.xml',
        'views/live_session_views.xml',
        'views/consignment_payout_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'pos_consignment/static/src/components/dashboard.js',
            'pos_consignment/static/src/components/dashboard.xml',
            'pos_consignment/static/src/components/dashboard.scss',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}