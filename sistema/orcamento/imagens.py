"""Imagens tiradas dos comprovantes em PDF (pedido de 30/11/2026: ver a foto do produto e a página do site sem abrir o PDF).

O PDF que o sistema guarda é a página inteira do anúncio, como o navegador imprime — e a foto do produto vai dentro dele. Daqui saem:
- 'foto':    a foto do produto: a maior imagem quase quadrada da 1ª página (logos e faixas ficam de fora), recortada da própria página;
- 'mini':    a 1ª página inteira, pequena (para a vaga, ou quando o PDF não tem foto de produto);
- 'pagina':  uma página inteira, grande, para ver no visor.
Nada vem da internet: funciona sem conexão e mostra exatamente o que a Secretaria vai ver. As imagens ficam guardadas fora do OneDrive
(PASTA_LOCAL/miniaturas); o comprovante é imutável (o nome tem o SHA-256), então a imagem feita uma vez vale para sempre.
"""
import hashlib
import os
import threading

from . import db

LARGURA = {'mini': 420, 'pagina': 1400}
FOTO_MAX = 440            # lado maior da foto recortada, em pixels
_TRAVA = threading.Lock()  # o MuPDF não pode desenhar em duas linhas de execução ao mesmo tempo


def _pasta():
    p = os.path.join(db.PASTA_LOCAL, 'miniaturas')
    os.makedirs(p, exist_ok=True)
    return p


def caminho_cache(rel, tipo, n=1):
    nome = hashlib.sha1(f'{rel}|{tipo}|{n}'.encode('utf-8')).hexdigest()
    return os.path.join(_pasta(), nome + ('.png' if tipo == 'foto' else '.jpg'))


def retangulo_da_foto(pg):
    """Onde está a foto do produto na página: a maior imagem quase quadrada (proporção entre 0,6 e 1,7), de pelo menos 60 pt, que não cobre
    a página inteira (fundo). None se não houver (vaga, proposta digitada, captura de tela)."""
    melhor = None
    area_pg = pg.rect.width * pg.rect.height
    for img in pg.get_images(full=True):
        try:
            retangulos = pg.get_image_rects(img[0])
        except Exception:
            continue
        for r in retangulos:
            r = r & pg.rect
            if r.is_empty or r.width < 60 or r.height < 60:
                continue
            if not 0.6 <= r.width / r.height <= 1.7 or r.width * r.height > area_pg * 0.45:
                continue
            if not melhor or r.width * r.height > melhor.width * melhor.height:
                melhor = r
    return melhor


def gerar(caminho_pdf, tipo, n=1):
    """(bytes, tipo de mídia) da imagem pedida, ou None (PDF que não abre, página que não existe, 'foto' que o PDF não tem)."""
    import pymupdf
    with _TRAVA:
        try:
            doc = pymupdf.open(caminho_pdf)
        except Exception:
            return None
        try:
            if tipo == 'foto':
                if doc.page_count < 1:
                    return None
                pg = doc[0]
                r = retangulo_da_foto(pg)
                if r is None:
                    return None
                z = min(3.0, FOTO_MAX / max(r.width, r.height))
                return pg.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=r).tobytes('png'), 'image/png'
            if not 1 <= n <= doc.page_count:
                return None
            pg = doc[n - 1]
            z = LARGURA.get(tipo, 420) / pg.rect.width
            return pg.get_pixmap(matrix=pymupdf.Matrix(z, z)).tobytes('jpg', jpg_quality=82), 'image/jpeg'
        except Exception:
            return None
        finally:
            doc.close()


def imagem(caminho_pdf, rel, tipo, n=1):
    """Como gerar, mas guardando o resultado: a segunda vez sai do disco. 'foto' que o PDF não tem vira a página pequena ('mini')."""
    if tipo not in ('foto', 'mini', 'pagina'):
        return None
    cache = caminho_cache(rel, tipo, n)
    if os.path.exists(cache):
        with open(cache, 'rb') as f:
            return f.read(), 'image/png' if cache.endswith('.png') else 'image/jpeg'
    if tipo == 'foto' and os.path.exists(cache + '.sem'):          # já se sabe que este PDF não tem foto de produto
        return imagem(caminho_pdf, rel, 'mini', 1)
    feito = gerar(caminho_pdf, tipo, n)
    if feito is None and tipo == 'foto':
        if os.path.exists(caminho_pdf):
            try:
                open(cache + '.sem', 'wb').close()
            except OSError:
                pass
        return imagem(caminho_pdf, rel, 'mini', 1)
    if feito is not None:
        try:
            tmp = cache + '.tmp'
            with open(tmp, 'wb') as f:
                f.write(feito[0])
            os.replace(tmp, cache)
        except OSError:
            pass
    return feito
