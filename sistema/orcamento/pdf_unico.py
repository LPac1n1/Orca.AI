"""Todos os comprovantes num PDF só, leve o bastante para o SP Sem Papel (pedido de 30/11/2026).

O SP Sem Papel aceita até 10 MB por documento (manuais do programa: "suporta o peso de até 10 MB"; "a documentação digitalizada não pode
ultrapassar 10 MB"). Os comprovantes de um projeto somam dezenas de MB. O que se faz, sem mexer no que a Secretaria exige:

- a ordem é a do pacote .zip (pacote.pesquisas_do_projeto): cargo por cargo, item por item, as 3 pesquisas; cada pesquisa com a página do
  anúncio e, em seguida, o Comprovante de Inscrição e de Situação Cadastral da empresa;
- as páginas continuam INTEIRAS e com o texto (nada vira imagem, nada é cortado, nada é escrito por cima): só as fotos e figuras de dentro
  das páginas são recomprimidas (96 dpi), as fontes ficam só com as letras usadas e o que se repete (o comprovante de CNPJ de uma empresa que
  aparece em várias pesquisas) é guardado uma vez;
- na frente, um sumário (item, pesquisa, empresa, CNPJ e página) e marcadores para navegar;
- se mesmo assim passar do limite, sai o menor número de partes, cada uma abaixo dele, sem separar as pesquisas de um mesmo item; as partes vão
  num .zip, e cada uma entra no SP Sem Papel como um documento.
"""
import datetime as dt
import html
import io
import os
import zipfile

from . import db
from .modelo import RubricaRH, descricao_generica, fontes_do_subitem
from .regras import cnpj_formatar

LIMITE_MB = 10             # SP Sem Papel
FOLGA = 0.94               # cada parte fica abaixo de 94% do limite (sumário, marcadores e a diferença entre "MB" de 1.000 e de 1.024)
DPI, QUALIDADE = 96, 55    # fotos e figuras dentro das páginas


def _blocos(p):
    """Cada pesquisa do orçamento, na ordem do plano, com o que o sumário e os marcadores precisam. grupo = o item (as pesquisas de um mesmo
    item nunca ficam em partes diferentes)."""
    out = []
    for r in p.rubricas:
        if isinstance(r, RubricaRH):
            for k, q in enumerate(r.pesquisas[:3]):
                if q.nome or q.evidencia.arquivo:
                    out.append(dict(grupo=(r.item, None), item=r.item, rubrica=r.cargo, sub=None, k=k, empresa=q.nome or 'empresa não informada',
                                    loja=q.plataforma, cnpj=q.cnpj, pdf=q.evidencia.arquivo, onde=f'item {r.item} ({r.cargo}), pesquisa {k + 1}'))
            continue
        for i, s in enumerate(r.subitens):
            nome = descricao_generica(s)
            for k, f in enumerate(fontes_do_subitem(r, s)[:3]):
                if f.nome or f.evidencia.arquivo:
                    out.append(dict(grupo=(r.item, i), item=r.item, rubrica=r.descricao, sub=nome if len(r.subitens) > 1 else None, k=k,
                                    empresa=f.nome or 'fornecedor não informado', loja=f.plataforma, cnpj=f.cnpj, pdf=f.evidencia.arquivo,
                                    onde=f'item {r.item} ({r.descricao}) / {nome}, pesquisa {k + 1}'))
    return out


def _recomprimir_imagens(d):
    """Troca, no próprio lugar, cada foto ou figura grande por uma versão em JPEG a DPI pontos por polegada (no tamanho em que aparece na
    página). Só o conteúdo da imagem muda: o desenho das páginas, os fundos e o texto ficam como estão. (A rewrite_images do PyMuPDF não serve:
    ela reescreve o conteúdo das páginas e perde os padrões de fundo que o Chrome usa — teste de 30/11/2026, 69 comprovantes estragados.)"""
    import pymupdf
    exibida = {}                                   # xref -> maior largura em que a imagem aparece (pontos)
    for pg in d:
        try:
            for info in pg.get_image_info(xrefs=True):
                if info.get('xref'):
                    larg = abs(info['bbox'][2] - info['bbox'][0])
                    exibida[info['xref']] = max(exibida.get(info['xref'], 0), larg)
        except Exception:
            continue
    mascaras = set()
    for x in range(1, d.xref_length()):
        try:
            if d.xref_get_key(x, 'Subtype')[1] == '/Image':
                m = d.xref_get_key(x, 'SMask')
                if m[0] == 'xref':
                    mascaras.add(int(m[1].split()[0]))
        except Exception:
            continue
    pg0 = d[0]
    for x in range(1, d.xref_length()):
        try:
            if x in mascaras or d.xref_get_key(x, 'Subtype')[1] != '/Image' or d.xref_get_key(x, 'ImageMask')[1] == 'true':
                continue
            antes = len(d.xref_stream_raw(x) or b'')
            if antes < 25_000:
                continue
            pix = pymupdf.Pixmap(d, x)
            if pix.n - pix.alpha not in (1, 3):
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            if pix.alpha:
                pix = pymupdf.Pixmap(pix, 0)
            larg_pt = exibida.get(x) or 0
            alvo_px = int(larg_pt / 72 * DPI) if larg_pt else 1000          # sem saber onde aparece: no máximo 1000 pixels de largura
            if alvo_px and pix.width > alvo_px * 1.15:
                pix = pymupdf.Pixmap(pix, alvo_px, max(1, round(pix.height * alvo_px / pix.width)), None)
            novo = pix.tobytes('jpg', jpg_quality=QUALIDADE)
            if len(novo) < antes * 0.85:
                m = d.xref_get_key(x, 'SMask')                                 # a transparência continua (a máscara é outra imagem)
                pg0.replace_image(x, stream=novo)
                if m[0] == 'xref':
                    d.xref_set_key(x, 'SMask', m[1])
        except Exception:
            continue


def _comprimir(caminho):
    """(bytes, páginas) do PDF com as fotos recomprimidas e as fontes só com as letras usadas. As páginas e o texto continuam como estão."""
    import pymupdf
    with pymupdf.open(caminho) as d:
        _recomprimir_imagens(d)
        try:
            d.subset_fonts()
        except Exception:
            pass
        return d.tobytes(garbage=4, deflate=True, use_objstms=1), d.page_count


def _mb(n):
    return f'{n / 1_000_000:.1f}'.replace('.', ',') + ' MB'


def _sumario(p, orgao, entradas, parte, total_partes, deslocamento):
    """As páginas do sumário (bytes de um PDF). entradas: [dict(item, rubrica, sub, k, empresa, loja, cnpj, pagina)]; deslocamento = quantas
    páginas o próprio sumário ocupa (para os números de página baterem)."""
    import pymupdf
    linhas = []
    atual = None
    for e in entradas:
        cab = (e['item'], e['rubrica'], e['sub'])
        if cab != atual:
            atual = cab
            titulo = f"Item {e['item']} — {e['rubrica']}" + (f" — {e['sub']}" if e['sub'] else '')
            linhas.append(f'<tr class="g"><td colspan="4">{html.escape(titulo)}</td></tr>')
        empresa = e['empresa'] + (f" ({e['loja']})" if e['loja'] and e['loja'].lower() not in e['empresa'].lower() else '')
        linhas.append(f"<tr><td>Pesquisa {e['k'] + 1}</td><td>{html.escape(empresa)}</td><td>{html.escape(cnpj_formatar(e['cnpj']) if e['cnpj'] else '—')}</td>"
                      f"<td class=\"n\">{e['pagina'] + deslocamento}</td></tr>")
    dados = [f'<b>Projeto:</b> {html.escape(p.nome)}']
    if p.proponente:
        dados.append(f'<b>Proponente:</b> {html.escape(p.proponente)}')
    if orgao:
        dados.append(f'<b>Órgão:</b> {html.escape(orgao)}')
    if p.processo:
        dados.append(f'<b>Processo:</b> {html.escape(p.processo)}')
    parte_txt = f' Parte {parte} de {total_partes}.' if total_partes > 1 else ''
    corpo = (f'<h1>Comprovantes das pesquisas de preço e de salário</h1><p>{" · ".join(dados)}</p>'
             f'<p class="a">Documento montado em {dt.datetime.now().strftime("%d/%m/%Y às %H:%M")}.{parte_txt} Cada pesquisa traz a página do anúncio, '
             f'como foi guardada (com o site, a data e o horário), seguida do Comprovante de Inscrição e de Situação Cadastral da empresa. '
             f'O número indica a página deste arquivo.</p>'
             f'<table><tr><th>Pesquisa</th><th>Empresa</th><th>CNPJ</th><th class="n">Página</th></tr>{"".join(linhas)}</table>')
    css = ('body { font-family: sans-serif; font-size: 9pt; } h1 { font-size: 14pt; margin: 0 0 6pt; } p { margin: 0 0 6pt; } p.a { color: #444; }'
           'table { width: 100%; border-collapse: collapse; } th { text-align: left; border-bottom: 1px solid #000; padding: 2pt 4pt; }'
           'td { padding: 1.5pt 4pt; border-bottom: 0.5px solid #ccc; } tr.g td { font-weight: bold; padding-top: 5pt; } .n { text-align: right; }')
    story = pymupdf.Story(html=corpo, user_css=css)
    buf = io.BytesIO()
    w = pymupdf.DocumentWriter(buf)
    folha = pymupdf.paper_rect('a4')
    mais = True
    while mais:
        dev = w.begin_page(folha)
        mais, _ = story.place(folha + (40, 40, -40, -40))
        story.draw(dev)
        w.end_page()
    w.close()
    return buf.getvalue()


def montar(p, pid, limite_mb=LIMITE_MB, ctx=None, orgao=''):
    """Monta o(s) PDF(s). Devolve dict(partes=[dict(nome, dados, paginas, tamanho, itens)], sem_pdf, sem_cnpj, total_antes, grande_demais)."""
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)          # avisos do MuPDF sobre recursos que faltam nas páginas das lojas: não mudam nada
    alvo = limite_mb * 1_000_000 * FOLGA
    blocos, sem_pdf, sem_cnpj = [], [], []
    cnpjs = {}                                          # arquivo do comprovante de CNPJ -> (bytes, páginas), comprimido uma vez só
    todos = _blocos(p)
    total_antes = 0
    for n, b in enumerate(todos):
        if ctx:
            ctx.progresso(5 + 75 * n / max(1, len(todos)), f'Comprimindo o comprovante {n + 1} de {len(todos)}: {b["onde"]}')
        ab = db.caminho_absoluto(b['pdf']) if b['pdf'] else None
        if not ab or not os.path.exists(ab):
            sem_pdf.append(b['onde'] + (f" — {b['empresa']}" if b['empresa'] else ''))
            continue
        try:
            total_antes += os.path.getsize(ab)
            b['dados'], b['paginas'] = _comprimir(ab)
        except Exception as e:
            sem_pdf.append(f"{b['onde']} — o PDF não abre ({type(e).__name__})")
            continue
        comp = p.comprovantes_cnpj.get(cnpj_formatar(b['cnpj'])) if b['cnpj'] else None
        ab_c = db.caminho_absoluto(comp['arquivo']) if comp and comp.get('arquivo') else None
        b['cnpj_arq'] = None
        if ab_c and os.path.exists(ab_c):
            if ab_c not in cnpjs:
                try:
                    total_antes += os.path.getsize(ab_c)
                    cnpjs[ab_c] = _comprimir(ab_c)
                except Exception:
                    cnpjs[ab_c] = None
            if cnpjs[ab_c]:
                b['cnpj_arq'] = ab_c
        if not b['cnpj_arq']:
            sem_cnpj.append(f"{b['onde']} — {b['empresa']}" + (f' ({cnpj_formatar(b["cnpj"])})' if b['cnpj'] else ' (sem CNPJ)'))
        blocos.append(b)
    if not blocos:
        raise ValueError('nenhuma pesquisa deste projeto tem o comprovante em PDF ainda: faça as pesquisas antes de montar o arquivo')

    # unidades que não se separam: as pesquisas de um mesmo item (um item que sozinho passa do limite se divide pesquisa por pesquisa)
    def corpo_de(bs):
        doc = pymupdf.open()
        entradas = []
        for b in bs:
            pagina = doc.page_count + 1
            with pymupdf.open(stream=b['dados']) as d:
                doc.insert_pdf(d)
            if b['cnpj_arq']:
                with pymupdf.open(stream=cnpjs[b['cnpj_arq']][0]) as d:
                    doc.insert_pdf(d)
            entradas.append(dict(b, pagina=pagina))
        return doc, entradas

    def medir(bs):
        """O tamanho de verdade do PDF juntado (o que se repete entre os comprovantes fica uma vez, então é menos que a soma)."""
        return len(corpo_de(bs)[0].tobytes(garbage=4, deflate=True, use_objstms=1))

    def estimar(bs):
        vistos, t = set(), 0
        for x in bs:
            t += len(x['dados'])
            if x['cnpj_arq'] and x['cnpj_arq'] not in vistos:
                vistos.add(x['cnpj_arq']); t += len(cnpjs[x['cnpj_arq']][0])
        return t
    grupos = []
    for b in blocos:
        if not grupos or grupos[-1][0]['grupo'] != b['grupo']:
            grupos.append([])
        grupos[-1].append(b)
    unidades = []
    for g in grupos:
        unidades += [[b] for b in g] if len(g) > 1 and estimar(g) > alvo else [g]

    if ctx:
        ctx.progresso(80, 'Medindo o tamanho do arquivo')
    real = medir(blocos)
    if real <= alvo:
        partes = [blocos]
    else:   # o menor número de partes, de tamanhos parecidos, cada uma conferida pelo tamanho de verdade
        import math
        fator = real / max(1, estimar(blocos))
        n_partes = math.ceil(real / alvo)
        while True:
            meta = min(alvo, real / n_partes * 1.04)
            partes, atual, soma = [], [], 0
            for u in unidades:
                t = estimar(u) * fator
                if atual and soma + t > meta and len(partes) < n_partes - 1:
                    partes.append(atual); atual, soma = [], 0
                atual += u; soma += t
            partes.append(atual)
            if all(medir(x) <= alvo for x in partes) or n_partes >= len(unidades):
                break
            n_partes += 1                                    # uma parte passou do limite: uma parte a mais, e de novo

    saida, grande_demais = [], []
    for n, bs in enumerate(partes, start=1):
        if ctx:
            ctx.progresso(80 + 18 * (n - 1) / len(partes), f'Juntando a parte {n} de {len(partes)}' if len(partes) > 1 else 'Juntando os comprovantes')
        corpo, entradas = corpo_de(bs)
        marcadores = []
        rascunho = pymupdf.open(stream=_sumario(p, orgao, entradas, n, len(partes), 0))   # quantas páginas o sumário ocupa
        desloc = rascunho.page_count
        doc = pymupdf.open(stream=_sumario(p, orgao, entradas, n, len(partes), desloc))
        if doc.page_count != desloc:                                                      # (os números maiores não mudam o tamanho do sumário)
            desloc = doc.page_count
            doc = pymupdf.open(stream=_sumario(p, orgao, entradas, n, len(partes), desloc))
        doc.insert_pdf(corpo)
        marcadores.append([1, 'Sumário', 1])
        atual = None
        for e in entradas:
            if e['item'] != (atual or (None,))[0]:
                marcadores.append([1, f"Item {e['item']} — {e['rubrica']}", e['pagina'] + desloc])
            if e['sub'] and (atual is None or (e['item'], e['sub']) != atual):
                marcadores.append([2, e['sub'], e['pagina'] + desloc])
            atual = (e['item'], e['sub'])
            marcadores.append([3 if e['sub'] else 2, f"Pesquisa {e['k'] + 1} — {e['loja'] or e['empresa']}", e['pagina'] + desloc])
        doc.set_toc(marcadores)
        doc.set_metadata(dict(title=f'Comprovantes das pesquisas — {p.nome}' + (f' (parte {n} de {len(partes)})' if len(partes) > 1 else ''),
                              subject='Pesquisas de preço e de salário, com os comprovantes de CNPJ', author=p.proponente or '', creator='', producer=''))
        dados = doc.tobytes(garbage=4, deflate=True, use_objstms=1)
        itens = sorted({b['item'] for b in bs})
        if len(dados) > limite_mb * 1_000_000:
            grande_demais.append(n)
        saida.append(dict(dados=dados, paginas=doc.page_count, tamanho=len(dados), itens=itens))
    base = _nome_arquivo(p.nome)
    for n, x in enumerate(saida, start=1):
        x['nome'] = f'Comprovantes - {base}.pdf' if len(saida) == 1 else f'Comprovantes - {base} - parte {n} de {len(saida)}.pdf'
    return dict(partes=saida, sem_pdf=sem_pdf, sem_cnpj=sem_cnpj, total_antes=total_antes, grande_demais=grande_demais, base=base)


def _nome_arquivo(t):
    import re
    t = re.sub(r'[\\/:*?"<>|\r\n\t]+', ' ', t or '').strip(' .')
    return re.sub(r'\s+', ' ', t)[:70].strip(' .') or 'projeto'


def _itens_txt(itens):
    if not itens:
        return ''
    return f'item {itens[0]}' if len(itens) == 1 else f'itens {itens[0]} a {itens[-1]}'


def gravar(resultado, pasta, prefixo):
    """Grava o resultado num arquivo para baixar: o PDF, ou um .zip com as partes. Devolve (caminho, nome para o download)."""
    os.makedirs(pasta, exist_ok=True)
    partes = resultado['partes']
    if len(partes) == 1:
        caminho = os.path.join(pasta, f'{prefixo}.pdf')
        with open(caminho, 'wb') as f:
            f.write(partes[0]['dados'])
        return caminho, partes[0]['nome']
    caminho = os.path.join(pasta, f'{prefixo}.zip')
    with zipfile.ZipFile(caminho, 'w', zipfile.ZIP_STORED) as z:     # o PDF já vem comprimido
        for x in partes:
            z.writestr(x['nome'], x['dados'])
        z.writestr('LEIA-ME.txt', '\r\n'.join(
            ['Comprovantes das pesquisas, em partes para o SP Sem Papel (até 10 MB por documento).', ''] +
            [f'- {x["nome"]}: {_itens_txt(x["itens"])}, {x["paginas"]} páginas, {_mb(x["tamanho"])}' for x in partes] +
            ['', 'No SP Sem Papel, inclua cada parte como um documento, na ordem. Cada uma começa com um sumário (item, pesquisa, empresa, CNPJ e página).']))
    return caminho, f'Comprovantes - {resultado.get("base") or "projeto"} ({len(partes)} partes).zip'


def descrever(resultado, limite_mb):
    """As linhas que a tela da tarefa mostra no fim."""
    partes = resultado['partes']
    linhas = []
    if len(partes) > 1:
        linhas.append(f'Os comprovantes não cabem em {limite_mb} MB num arquivo só, mesmo comprimidos ({_mb(resultado["total_antes"])} antes de comprimir), sem '
                      f'transformar as páginas em imagem — o que a Secretaria não aceita. Saíram {len(partes)} partes, cada uma abaixo de {limite_mb} MB, sem '
                      f'separar as pesquisas de um mesmo item. No SP Sem Papel, inclua cada parte como um documento, na ordem.')
    for n, x in enumerate(partes, start=1):
        rotulo = f'Parte {n} de {len(partes)}' if len(partes) > 1 else 'O arquivo'
        linhas.append(f'{rotulo}: {_itens_txt(x["itens"])}, {x["paginas"]} páginas, {_mb(x["tamanho"])}.')
    for n in resultado['grande_demais']:
        linhas.append(f'A parte {n} passou de {limite_mb} MB porque um comprovante sozinho já é maior que isso. Abra a pesquisa e guarde a página de novo, '
                      f'ou anexe um PDF menor.')
    if resultado['sem_pdf']:
        linhas.append(f'{len(resultado["sem_pdf"])} pesquisa(s) ficaram de fora por não ter o comprovante em PDF: ' + '; '.join(resultado['sem_pdf'][:8])
                      + ('…' if len(resultado['sem_pdf']) > 8 else '') + '.')
    if resultado['sem_cnpj']:
        linhas.append(f'{len(resultado["sem_cnpj"])} pesquisa(s) entraram sem o comprovante de CNPJ da empresa (emita e importe em "CNPJs e comprovantes"): '
                      + '; '.join(resultado['sem_cnpj'][:8]) + ('…' if len(resultado['sem_cnpj']) > 8 else '') + '.')
    return linhas
