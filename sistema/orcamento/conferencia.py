"""Conferência rápida das pesquisas (pedido de 30/11/2026: "revisar os produtos e cargos de maneira rápida, sem ter que ficar abrindo e
saindo de um por um para ver se realmente é o mesmo produto, se o cargo está batendo").

Monta, para cada cargo e cada item de material, o que foi pedido e as 3 pesquisas lado a lado: o título que o site mostra, a loja ou empresa,
o preço ou salário, a foto (tirada do comprovante, ver imagens.py), o endereço e o PDF. As palavras de um anúncio que não aparecem nos outros
dois (ou, na vaga, que não estão no título do cargo) ficam marcadas: é onde costuma estar a diferença (400 g × 500 g, Integral × Tradicional,
Assistente × Auxiliar).

A marca "conferido" fica guardada com uma assinatura das pesquisas: se uma pesquisa muda depois (outra loja, outro preço, outro comprovante),
o item volta a "falta conferir" sozinho.
"""
import hashlib
import json
import re
import unicodedata

from .modelo import RubricaRH, fontes_do_subitem, pedido_do_subitem

VAZIAS = {'de', 'da', 'do', 'das', 'dos', 'com', 'para', 'e', 'o', 'a', 'os', 'as', 'em', 'no', 'na', 'nos', 'nas', 'por', 'p'}
UNIDADE = re.compile(r'(\d)\s+(g|kg|mg|ml|l|lt|mm|cm|m|un|und|fl|fls|folhas|h)\b')
PALAVRA = re.compile(r'[0-9A-Za-zÀ-ÿ]+(?:[.,][0-9]+)?')


def _sem_acento(t):
    return unicodedata.normalize('NFKD', t or '').encode('ascii', 'ignore').decode().lower().replace(',', '.')


def _palavras(t):
    """As palavras de um texto, sem acento e em minúsculas; '400 g' também conta como '400g' (as lojas escrevem dos dois jeitos)."""
    t = _sem_acento(t)
    soltas = set(re.findall(r'[a-z0-9]+(?:\.[0-9]+)?', t))
    juntas = set(re.findall(r'[a-z0-9]+(?:\.[0-9]+)?', UNIDADE.sub(r'\1\2', t)))
    separadas = set()                                                                       # '400g' também é '400' + 'g'
    for w in soltas | juntas:
        m = re.match(r'^(\d+(?:\.\d+)?)([a-z]+)$', w)
        if m:
            separadas.update(m.groups())
    return soltas | juntas | separadas


def marcar_diferencas(texto, outros):
    """O texto em pedaços [(pedaço, diferente?)], na grafia original. Diferente = palavra (2 letras ou mais, fora de/com/para…) que não aparece
    em NENHUM dos outros textos. Sem outros textos para comparar, nada fica marcado."""
    if not texto:
        return []
    outros = [o for o in outros if o]
    conhecidas = set().union(*[_palavras(o) for o in outros]) if outros else None
    partes, pos = [], 0
    for m in PALAVRA.finditer(texto):
        if m.start() > pos:
            partes.append((texto[pos:m.start()], False))
        w = _sem_acento(m.group(0))
        diferente = bool(conhecidas is not None and len(w) > 1 and w not in VAZIAS and w not in conhecidas)
        partes.append((m.group(0), diferente))
        pos = m.end()
    if pos < len(texto):
        partes.append((texto[pos:], False))
    return partes


def _assinatura(dados):
    return hashlib.sha1(json.dumps(dados, ensure_ascii=False, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:16]


def _ev(f):
    ev = f.evidencia if f else None
    return dict(url=(ev.url if ev else None) or None, arquivo=(ev.arquivo if ev else None) or None, problema=(ev.problema if ev else None) or None,
                origem=ev.origem if ev else None)


def itens(p):
    """[dict] de cada cargo e de cada item de material, na ordem do plano. Cada um com: tipo ('rh' | 'mat'), chave, assinatura, item (número
    do item do plano), parte (para os filtros), grupo (nome da rubrica), titulo, pedido, detalhes, link_item e pesquisas (3, na ordem)."""
    out = []
    for r in sorted(p.rubricas, key=lambda x: x.item):
        if isinstance(r, RubricaRH):
            ref = ' '.join(x for x in (r.cargo, r.titulo_em_uso) if x)
            pesq = []
            for k in range(3):
                q = r.pesquisas[k] if k < len(r.pesquisas) else None
                titulo = (q.titulo_vaga if q else None) or ''
                vazia = q is None or not (q.nome or q.cnpj or q.valor or q.faixa_min or q.evidencia.arquivo)   # o cargo novo já vem com 3 pesquisas em branco
                pesq.append(dict(k=k, vazia=vazia, nome=q.nome if q else '', plataforma=q.plataforma if q else None, cnpj=q.cnpj if q else '',
                                 valor=(q.valor or q.faixa_min) if q else None, faixa_min=q.faixa_min if q else None, faixa_max=q.faixa_max if q else None,
                                 titulo=titulo, partes=marcar_diferencas(titulo, [ref]), data=q.data_pesquisa if q else None, **_ev(q)))
            assinatura = _assinatura([r.cargo, r.titulo_em_uso, r.horas_mes] + [
                [x['nome'], x['cnpj'], x['valor'], x['faixa_max'], x['titulo'], x['url'], x['arquivo']] for x in pesq])
            out.append(dict(tipo='rh', chave=f'rh:{r.item}', assinatura=assinatura, item=r.item, parte='rh', grupo='Mão de obra',
                            titulo=r.cargo, pedido=ref, rubrica=r, sub=None, indice=None, link_item=f'/rh/{r.item}', pesquisas=pesq,
                            chave_situacao=f'Item {r.item}'))
        else:
            for i, s in enumerate(r.subitens):
                fs = fontes_do_subitem(r, s)
                titulos = [(s.produtos[k] if k < len(s.produtos or []) else None) or '' for k in range(3)]
                pesq = []
                for k in range(3):
                    f = fs[k] if k < len(fs) else None
                    preco = s.precos[k] if k < len(s.precos or []) else None
                    outros = [t for j, t in enumerate(titulos) if j != k]
                    vazia = not preco and (f is None or not (f.nome or f.evidencia.arquivo))
                    pesq.append(dict(k=k, vazia=vazia, nome=f.nome if f else '', plataforma=f.plataforma if f else None,
                                     cnpj=f.cnpj if f else '', valor=preco, titulo=titulos[k], partes=marcar_diferencas(titulos[k], outros),
                                     data=f.data_pesquisa if f else None, ean=(s.eans[k] if k < len(s.eans or []) else None), **_ev(f)))
                pedido = pedido_do_subitem(s)
                assinatura = _assinatura([pedido, s.descricao, s.marca, s.especificacao, s.qtd] + [
                    [x['nome'], x['cnpj'], x['valor'], x['titulo'], x['url'], x['arquivo']] for x in pesq])
                out.append(dict(tipo='mat', chave=f'mat:{r.item}:{pedido}', assinatura=assinatura, item=r.item, parte=f'mat-{r.item}',
                                grupo=f'Item {r.item} — {r.descricao}', titulo=s.descricao, pedido=pedido, rubrica=r, sub=s, indice=i,
                                link_item=f'/mat/{r.item}#sub{i}', pesquisas=pesq,
                                chave_situacao=f'Item {r.item} – {r.descricao} / {s.descricao}'))
    return out


def situacao(it, conferidos):
    """'conferido' | 'mudou' (foi conferido, mas as pesquisas mudaram depois) | 'falta'."""
    c = conferidos.get(it['chave'])
    if not c:
        return 'falta'
    return 'conferido' if c['assinatura'] == it['assinatura'] else 'mudou'
