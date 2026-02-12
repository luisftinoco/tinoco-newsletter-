HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Tinoco.io | Mercado Hoje</title>
    <!--[if mso]>
    <style type="text/css">
        body, table, td { font-family: Arial, Helvetica, sans-serif !important; }
    </style>
    <![endif]-->
    <style>
        body { font-family: 'Inter', Arial, Helvetica, sans-serif; line-height: 1.6; color: #1e293b; margin: 0; padding: 0; background-color: #f8fafc; }
        .container { max-width: 600px; margin: 20px auto; background: #ffffff; border-radius: 12px; overflow: hidden; }
        .analysis-text { font-size: 15px; color: #334155; line-height: 1.7; }
        .analysis-text b { color: #0f172a; }
        .analysis-text a { color: #1a2a6c; text-decoration: none; font-weight: 600; }
        .cookie-item { margin-bottom: 12px; font-size: 14px; }
        .cookie-item a { color: #1a2a6c; text-decoration: none; font-weight: 600; }
        .up { color: #10b981; }
        .down { color: #ef4444; }
        @media (max-width: 480px) {
            .container { margin: 0; border-radius: 0; }
        }
    </style>
</head>
<body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #1e293b; margin: 0; padding: 0; background-color: #f8fafc;">

    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color: #f8fafc;">
        <tr>
            <td align="center" style="padding: 20px 10px;">
                <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" class="container" style="max-width: 600px; width: 100%; background-color: #ffffff; border-radius: 12px; overflow: hidden; box-shadow: 0 10px 25px rgba(0,0,0,0.05);">

                    <!-- HEADER -->
                    <tr>
                        <td style="background-color: #ffffff; padding: 40px 30px 25px 30px; text-align: left;">
                            <!--[if mso]>
                            <table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td>
                            <![endif]-->
                            <img src="{{LOGO_URL}}" alt="Tinoco.io &mdash; Mercado sem ru&iacute;do" width="220"
                                 style="display: block; max-width: 220px; width: 100%; height: auto; border: 0; outline: none; text-decoration: none; font-family: Georgia, 'Times New Roman', serif; font-size: 24px; color: #0f172a;"
                            />
                            <!--[if mso]>
                            </td></tr></table>
                            <![endif]-->
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top: 20px; border-top: 1px solid #e2e8f0; padding-top: 12px;">
                                <tr>
                                    <td style="font-size: 13px; color: #64748b; font-family: Arial, sans-serif;">
                                        Mercado Hoje | {{DATA}}
                                    </td>
                                    <td align="right">
                                        <span style="background-color: #0f172a; padding: 4px 10px; border-radius: 20px; font-weight: 600; font-size: 11px; text-transform: uppercase; color: #fdbb2d; font-family: Arial, sans-serif;">{{TEMPO_LEITURA}} LEITURA</span>
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <!-- CONTENT -->
                    <tr>
                        <td style="padding: 30px;">

                            <!-- Saudacao -->
                            <div style="font-size: 16px; margin-bottom: 25px; border-bottom: 2px solid #f8fafc; padding-bottom: 20px; font-family: Arial, sans-serif; color: #1e293b;">
                                {{SAUDACAO}}
                            </div>

                            <!-- Em 30 segundos -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, sans-serif;">EM 30 SEGUNDOS</div>
                                <div style="background-color: #f1f5f9; border-radius: 8px; padding: 20px; font-size: 14px; font-family: Arial, sans-serif; color: #1e293b;">
                                    {{RESUMO_RAPIDO}}
                                </div>
                            </div>

                            <!-- Painel de Indicadores -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, sans-serif;">PAINEL</div>
                                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin: 10px 0 20px 0;">
                                    <tr>
                                        <td width="48%" style="padding: 0 2% 10px 0; vertical-align: top;">
                                            <div style="background-color: #f8fafc; padding: 16px; border-radius: 10px; border: 1px solid #e2e8f0;">
                                                <span style="font-size: 11px; color: #64748b; font-weight: 600; text-transform: uppercase; display: block; margin-bottom: 4px; font-family: Arial, sans-serif;">D&oacute;lar</span>
                                                <span style="font-size: 20px; font-weight: 700; color: #0f172a; font-family: Arial, sans-serif;">R$ {{DOLAR_VALOR}}</span>
                                                <span class="{{DOLAR_CLASSE}}" style="font-size: 13px; font-weight: 600; margin-left: 5px;">{{DOLAR_VARIACAO}}%</span>
                                            </div>
                                        </td>
                                        <td width="48%" style="padding: 0 0 10px 2%; vertical-align: top;">
                                            <div style="background-color: #f8fafc; padding: 16px; border-radius: 10px; border: 1px solid #e2e8f0;">
                                                <span style="font-size: 11px; color: #64748b; font-weight: 600; text-transform: uppercase; display: block; margin-bottom: 4px; font-family: Arial, sans-serif;">Ibovespa</span>
                                                <span style="font-size: 20px; font-weight: 700; color: #0f172a; font-family: Arial, sans-serif;">{{IBOV_VALOR}}</span>
                                                <span class="{{IBOV_CLASSE}}" style="font-size: 13px; font-weight: 600; margin-left: 5px;">{{IBOV_VARIACAO}}%</span>
                                            </div>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td width="48%" style="padding: 0 2% 0 0; vertical-align: top;">
                                            <div style="background-color: #f8fafc; padding: 16px; border-radius: 10px; border: 1px solid #e2e8f0;">
                                                <span style="font-size: 11px; color: #64748b; font-weight: 600; text-transform: uppercase; display: block; margin-bottom: 4px; font-family: Arial, sans-serif;">CDI</span>
                                                <span style="font-size: 20px; font-weight: 700; color: #0f172a; font-family: Arial, sans-serif;">{{CDI_VALOR}}</span>
                                            </div>
                                        </td>
                                        <td width="48%" style="padding: 0 0 0 2%; vertical-align: top;">
                                            <div style="background-color: #f8fafc; padding: 16px; border-radius: 10px; border: 1px solid #e2e8f0;">
                                                <span style="font-size: 11px; color: #64748b; font-weight: 600; text-transform: uppercase; display: block; margin-bottom: 4px; font-family: Arial, sans-serif;">IPCA 12m</span>
                                                <span style="font-size: 20px; font-weight: 700; color: #0f172a; font-family: Arial, sans-serif;">{{IPCA_VALOR}}</span>
                                            </div>
                                        </td>
                                    </tr>
                                </table>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, sans-serif;">
                                    {{RESUMO_IBOV}}
                                </div>
                            </div>

                            <div style="height: 1px; background-color: #e2e8f0; margin: 30px 0;"></div>

                            <!-- Destaques Brasil -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, sans-serif;">DESTAQUES BRASIL</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, sans-serif;">
                                    {{NOTICIAS_IBOV}}
                                </div>
                            </div>

                            <!-- Macro Brasil -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, sans-serif;">MACRO</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, sans-serif;">
                                    {{CONTEUDO_ECONOMIA}}
                                </div>
                            </div>

                            <!-- Mercado Global (NOVO) -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, sans-serif;">MUNDO</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, sans-serif;">
                                    {{MUNDO_RESUMO}}
                                </div>
                            </div>

                            <!-- Cripto (NOVO) -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, sans-serif;">CRIPTO</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, sans-serif;">
                                    {{CRIPTO_RESUMO}}
                                </div>
                            </div>

                            <!-- Mercado Imobiliario -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, sans-serif;">IMOBILI&Aacute;RIO</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, sans-serif;">
                                    {{CONTEUDO_IMOBILIARIO}}
                                </div>
                            </div>

                            <div style="height: 1px; background-color: #e2e8f0; margin: 30px 0;"></div>

                            <!-- Radar Rapido -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, sans-serif;">RADAR R&Aacute;PIDO</div>
                                <div style="border-left: 2px solid #e2e8f0; padding-left: 15px; margin-top: 15px; font-family: Arial, sans-serif; font-size: 14px; color: #1e293b;">
                                    {{BITE_SIZED}}
                                </div>
                            </div>

                            <!-- Oportunidades -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, sans-serif;">PONTOS DE ATEN&Ccedil;&Atilde;O</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, sans-serif;">
                                    {{OPORTUNIDADES}}
                                </div>
                            </div>

                            <div style="height: 1px; background-color: #e2e8f0; margin: 30px 0;"></div>

                            <!-- O QUE ISSO MUDA? (NOVO — fechamento obrigatório) -->
                            <div style="margin-bottom: 35px;">
                                <div style="font-size: 14px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 20px; border-left: 4px solid #fdbb2d; padding-left: 12px; font-family: Arial, sans-serif;">O QUE ISSO MUDA?</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; background-color: #fffbeb; border-radius: 8px; padding: 20px; border: 1px solid #fef3c7; font-family: Arial, sans-serif;">
                                    {{O_QUE_ISSO_MUDA}}
                                </div>
                            </div>

                        </td>
                    </tr>

                    <!-- FOOTER -->
                    <tr>
                        <td style="background-color: #0f172a; color: #94a3b8; padding: 40px 30px; text-align: center; font-size: 12px; font-family: Arial, sans-serif;">
                            <div style="width: 40px; height: 2px; background-color: #fdbb2d; margin: 0 auto 15px auto;"></div>
                            <p style="margin: 5px 0;"><strong style="color: #ffffff; font-size: 16px; letter-spacing: 1px;">Tinoco.io</strong></p>
                            <p style="margin: 5px 0; color: #fdbb2d; font-weight: 600;">Mercado sem ru&iacute;do.</p>
                            <p style="margin: 10px 0 0 0;">Conte&uacute;do informativo. N&atilde;o &eacute; recomenda&ccedil;&atilde;o de investimento.</p>
                            <p style="margin-top: 20px;">
                                <a href="#" style="color: #fdbb2d; text-decoration: none; font-weight: 600;">Privacidade</a> &nbsp;|&nbsp;
                                <a href="#" style="color: #fdbb2d; text-decoration: none; font-weight: 600;">Configura&ccedil;&otilde;es</a> &nbsp;|&nbsp;
                                <a href="#" style="color: #fdbb2d; text-decoration: none; font-weight: 600;">Descadastrar</a>
                            </p>
                        </td>
                    </tr>

                </table>
            </td>
        </tr>
    </table>

</body>
</html>
"""
