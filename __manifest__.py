# -*- coding: utf-8 -*-
{
    'name': 'Cotizacion Boson',
    'version': '18.0.1.0.0',
    'summary': 'Formato de cotizacion y pedido basado en el layout Boson',
    'author': 'Custom Development',
    'category': 'Sales/Sales',
    'license': 'LGPL-3',
    'depends': [
        'sale',
        'l10n_pe_edi_nubefact_ose',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/res_company_views.xml',
        'views/sale_order_views.xml',
        'wizard/sale_order_xlsx_import_wizard_views.xml',
        'views/report_saleorder_templates.xml',
        'views/report_saleorder_actions.xml',
    ],
    'installable': True,
    'application': False,
    'external_dependencies': {
        'python': ['openpyxl'],
    },
}
