"""O que a SEJC pede dos comprovantes das pesquisas de preço (diligência de 26/11/2026, com base no Decreto Estadual nº 67.888/2023).

- O comprovante é a página em PDF, com o site consultado, a data e o horário da pesquisa. Capturas de tela (prints), trechos recortados das
  páginas e links não valem, e nada pode ficar por cima do conteúdo. Os PDFs que o sistema guardou até 26/11/2026 tinham uma faixa amarela
  no alto da página e só as primeiras páginas: `formato_antigo` os reconhece, e "Guardar de novo os comprovantes" os refaz no formato do
  navegador (produtos/evidencia.imprimir).
- Em plataforma que reúne várias lojas (marketplace: Mercado Livre, Magazine Luiza, Amazon…), o comprovante mostra a loja que vende e
  entrega, e são o nome e o CNPJ DELA que vão para a grade: `vendedor_no_comprovante`.
O texto de cada PDF é lido uma vez por execução (cache pelo caminho do arquivo)."""
import re
from urllib.parse import urlparse

# plataformas com várias lojas vendendo no mesmo site (o anúncio pode ser de outra empresa, com outro CNPJ)
MARKETPLACES = ('mercadolivre.com.br', 'magazineluiza.com.br', 'amazon.com.br', 'americanas.com.br', 'submarino.com.br', 'shoptime.com.br',
                'casasbahia.com.br', 'pontofrio.com.br', 'extra.com.br', 'carrefour.com.br', 'shopee.com.br', 'casaevideo.com.br', 'paguemenos.com.br',
                'kabum.com.br', 'aliexpress.com', 'netshoes.com.br', 'madeiramadeira.com.br', 'leroymerlin.com.br')
# "Vendido e entregue por americanas", "Vendido por Fulano e entregue por Magalu", "Vendedor: Fulano" — o nome vai até a pontuação ou o fim da linha
VENDIDO = re.compile(r'(?:vendid[oa]\s+(?:e\s+entregue\s+)?por|vendedor\s*:|loja\s+oficial\s*:?|vendido\s+e\s+enviado\s+por)\s*'
                     r'([^\n|•·,.;:()]{2,60}?)(?=\s+e\s+(?:entregue|enviado)\b|\s*[\n|•·,.;:()]|\s*$)', re.I)

_TEXTO = {}


def texto(rel):
    """O texto do PDF guardado (vazio se o arquivo não existe ou não tem texto), lido uma vez só."""
    if not rel:
        return ''
    if rel not in _TEXTO:
        from .servico import texto_do_pdf
        _TEXTO[rel] = texto_do_pdf(rel)
    return _TEXTO[rel]


def formato_antigo(rel):
    """O PDF guardado pelo sistema é do formato que a SEJC recusou (faixa amarela por cima da página, só as primeiras páginas)?"""
    from .produtos.evidencia import FAIXAS_ANTIGAS
    return bool(FAIXAS_ANTIGAS.search(texto(rel)[:5000]))


def parece_imagem(rel):
    """O PDF não tem texto (é uma imagem: captura de tela ou página escaneada)? Arquivo que não existe: não dá para dizer, então não."""
    from . import db
    import os
    if not rel or not os.path.exists(db.caminho_absoluto(rel)):
        return False
    return len(texto(rel).strip()) < 120


def eh_marketplace(url):
    host = (urlparse(url or '').hostname or '').lower()
    return any(host == d or host.endswith('.' + d) for d in MARKETPLACES)


def _sa(s):
    import unicodedata
    return re.sub(r'[^a-z0-9 ]+', ' ', ''.join(ch for ch in unicodedata.normalize('NFD', (s or '').lower()) if unicodedata.category(ch) != 'Mn'))


def vendedor_no_comprovante(rel):
    """O nome da loja que vende e entrega, como o comprovante escreve ("vendido e entregue por …"), ou None se ele não diz."""
    m = VENDIDO.search(re.sub(r'[ \t]+', ' ', texto(rel)))
    return m.group(1).strip() if m else None


def nome_fantasia(cnpj):
    """O nome fantasia do CNPJ na base da Receita deste computador ('' se não há base ou o CNPJ não está nela)."""
    try:
        from . import cnpj_base
        return (cnpj_base.por_cnpj(cnpj) or {}).get('fantasia') or ''
    except Exception:
        return ''


def mesmo_vendedor(escrito, nome_na_grade):
    """O vendedor escrito no comprovante é a empresa da grade? Basta uma palavra que identifique (mais de 2 letras, fora as genéricas)."""
    genericas = {'ltda', 'sa', 'me', 'epp', 'eireli', 'comercio', 'de', 'da', 'do', 'e', 'loja', 'oficial', 'store', 'brasil', 'distribuidora'}
    a = {w for w in _sa(escrito).split() if len(w) > 2 and w not in genericas}
    b = {w for w in _sa(nome_na_grade).split() if len(w) > 2 and w not in genericas}
    return bool(a & b) or (bool(a) and _sa(escrito).replace(' ', '') in _sa(nome_na_grade).replace(' ', ''))
