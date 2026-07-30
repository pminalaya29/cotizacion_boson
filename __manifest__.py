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
        'views/res_company_views.xml',
        'views/report_saleorder_templates.xml',
        'views/report_saleorder_actions.xml',
    ],
    'installable': True,
    'application': False,
}
