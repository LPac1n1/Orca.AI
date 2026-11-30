"""Pedido de 30/11/2026: todos os comprovantes num PDF só, leve o bastante para o SP Sem Papel (até 10 MB por documento). As páginas continuam
inteiras e com o texto; só as fotos de dentro delas são recomprimidas; se não couber, sai em partes, sem separar as pesquisas de um item."""
import io
import os
import time

import pymupdf

from test_v07 import cliente, _novo   # noqa: F401
from test_diligencia_sejc import _projeto_com_itens


def _pagina_com_foto(texto, lado=1500, exibida=300, ruido=True):
    """Uma página de loja: texto e uma foto grande (ruído: não se comprime sozinha), exibida com `exibida` pontos de largura."""
    d = pymupdf.open()
    pg = d.new_page(width=842, height=595)
    amostras = os.urandom(lado * lado * 3) if ruido else bytes(lado * lado * 3)
    pix = pymupdf.Pixmap(pymupdf.csRGB, lado, lado, amostras, 0)
    pg.insert_image(pymupdf.Rect(40, 120, 40 + exibida, 120 + exibida), pixmap=pix)
    pg.insert_text((40, 60), texto, fontsize=11)
    return d.tobytes(deflate=True)


def _esperar(tid):
    from orcamento import tarefas
    for _ in range(600):
        t = tarefas.ler(tid)
        if t['estado'] not in ('rodando', 'na fila'):
            return t
        time.sleep(0.1)
    raise AssertionError('a tarefa não terminou')


def test_compressao_mantem_a_pagina_e_o_texto(tmp_path):
    from orcamento import pdf_unico
    original = _pagina_com_foto('27/11/2026, 10:30 Leite UHT Integral 1L R$ 5,58 https://loja.exemplo/leite')
    arq = tmp_path / 'loja.pdf'
    arq.write_bytes(original)
    dados, paginas = pdf_unico._comprimir(str(arq))
    assert paginas == 1 and len(dados) < len(original) / 5                                        # a foto de 1500 px vira o tamanho em que aparece
    a, b = pymupdf.open(stream=original)[0], pymupdf.open(stream=dados)[0]
    assert a.get_text() == b.get_text()                                                            # o texto continua o mesmo (não virou imagem)
    assert [i['bbox'] for i in a.get_image_info()] == [i['bbox'] for i in b.get_image_info()]       # a foto no mesmo lugar e do mesmo tamanho
    w = b.get_image_info()[0]['width']
    assert w <= 300 / 72 * pdf_unico.DPI * 1.2 and len(b.get_drawings()) == len(a.get_drawings())


def test_um_pdf_so_com_sumario_e_marcadores(cliente):
    from orcamento import db, orgaos, pdf_unico
    pid = _projeto_com_itens(cliente)
    p = db.carregar(pid)[0]
    res = pdf_unico.montar(p, pid, 10, orgao=orgaos.do_projeto(p).nome)
    assert len(res['partes']) == 1 and not res['sem_pdf'] and len(res['sem_cnpj']) == 6           # 6 pesquisas, nenhuma com o comprovante de CNPJ ainda
    x = res['partes'][0]
    d = pymupdf.open(stream=x['dados'])
    sumario = d[0].get_text()
    assert 'Comprovantes das pesquisas de preço e de salário' in sumario and 'Projeto: T' in sumario and 'Leite 1L' in sumario
    assert 'Italac' not in sumario                                                                 # a descrição sem a marca (diligência, R19)
    assert d.page_count == 1 + 6 and x['nome'] == 'Comprovantes - T.pdf' and x['tamanho'] < 10_000_000
    toc = d.get_toc()
    assert toc[0] == [1, 'Sumário', 1] and [1, 'Item 1 — Alimentação', 2] in toc and [2, 'Leite 1L', 2] in toc and [3, 'Pesquisa 1 — LOJA ALFA LTDA', 2] in toc
    assert 'Leite UHT Integral 1L R$ 5,58' in d[1].get_text()                                     # a página do comprovante, como foi guardada
    linhas = pdf_unico.descrever(res, 10)
    assert linhas[0].startswith('O arquivo: item 1, 7 páginas,') and any('sem o comprovante de CNPJ' in l for l in linhas)


def test_em_partes_quando_nao_cabe(cliente):
    from orcamento import db, pdf_unico
    from orcamento.modelo import Evidencia, Fonte, Subitem
    pid = _novo(cliente)
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'material', 'nome': 'Limpeza', 'regra': 'mercado', 'meses': '10'})
    p = db.carregar(pid)[0]
    subs = []
    for i, nome in enumerate(('Detergente', 'Sabão', 'Esponja', 'Álcool')):
        fontes = []
        for k in range(3):   # fotos que não se comprimem: cada pesquisa fica com uns 150 kB, cada item cabe sozinho em 1 MB
            sha, rel = db.guardar_arquivo(pid, f'{i}_{k}.pdf', _pagina_com_foto(f'{nome} loja {k} R$ 5,00', lado=420, exibida=420))
            fontes.append(Fonte(nome=f'LOJA {k}', cnpj='', evidencia=Evidencia(arquivo=rel, sha256=sha, origem='navegador')))
        subs.append(Subitem(descricao=nome, qtd=1, precos=[500, 500, 500], fontes=fontes, produtos=[nome] * 3))
    p.rubricas[0].subitens = subs
    db.salvar(pid, p)
    res = pdf_unico.montar(db.carregar(pid)[0], pid, 1)                                          # limite de 1 MB para o teste
    partes = res['partes']
    assert len(partes) >= 2 and all(x['tamanho'] <= 1_000_000 for x in partes)
    vistos = []
    for x in partes:   # as 3 pesquisas de um item ficam juntas, e a ordem é a do plano
        toc = pymupdf.open(stream=x['dados']).get_toc()
        itens = [t[1] for t in toc if t[0] == 2]
        assert sum(1 for t in toc if t[0] == 3) == 3 * len(itens), toc
        vistos += itens
    assert vistos == ['Detergente', 'Sabão', 'Esponja', 'Álcool']
    assert partes[0]['nome'].endswith(f'- parte 1 de {len(partes)}.pdf') and 'Saíram' in pdf_unico.descrever(res, 1)[0]


def test_pela_tela_tarefa_e_download(cliente):
    pid = _projeto_com_itens(cliente)
    pag = cliente.get(f'/p/{pid}').text
    assert f'action="/p/{pid}/comprovantes-pdf"' in pag and 'Todos os comprovantes num PDF só' in pag and 'name="limite" value="10"' in pag
    r = cliente.post(f'/p/{pid}/comprovantes-pdf', data={'limite': '10'}, follow_redirects=False)
    tid = int(r.headers['location'].rsplit('/', 1)[-1])
    t = _esperar(tid)
    assert t['estado'] == 'concluída' and t['resultado']['rotulo'] == 'Baixar o PDF' and t['resultado']['ir_para'] == f'/p/{pid}/comprovantes-pdf/{tid}'
    b = cliente.get(f'/p/{pid}/comprovantes-pdf/{tid}')
    assert b.status_code == 200 and b.headers['content-type'] == 'application/pdf' and b.content[:5] == b'%PDF-'
    assert 'Comprovantes%20-%20T.pdf' in b.headers['content-disposition'] or 'Comprovantes - T.pdf' in b.headers['content-disposition']
    assert cliente.get(f'/p/{_novo(cliente)}/comprovantes-pdf/{tid}').status_code == 404                # só o projeto dono da tarefa
    tela = cliente.get(f'/tarefa/{tid}').text
    assert 'resultado-texto' in tela and 'Sites consultados' not in tela                            # juntar os comprovantes não consulta sites
