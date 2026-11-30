"""Usabilidade (28 e 30/11/2026): menu no alto e abas do projeto, situação do projeto, régua do teto, página inicial com um cartão por
projeto, verificação agrupada por regra (o texto repetido aparece uma vez), item anterior/seguinte, um item aberto por vez nas listas,
Ctrl+S e o passo a passo da IA dentro do sistema."""
import re
from types import SimpleNamespace as A

from test_v07 import cliente, _novo   # noqa: F401


def test_verificacao_agrupada_pela_regra_com_o_texto_repetido_uma_vez():
    import app
    explica = 'o comprovante guardado é do formato que a Secretaria recusou (faixa por cima da página e só as primeiras páginas).'
    lista = [A(regra='R18', gravidade='erro', item='Item 1 – Cozinheira', mensagem=f'pesquisa 1 (EMPRESA ALFA LTDA): {explica}'),
             A(regra='R04', gravidade='erro', item='Item 2 – Leite', mensagem='valor no plano acima da média'),
             A(regra='R18', gravidade='erro', item='Item 1 – Cozinheira', mensagem=f'pesquisa 2 (BETA COMERCIO SA): {explica}'),
             A(regra='R18', gravidade='atencao', item='Item 3 – Arroz', mensagem='pesquisa 3 (GAMA): o PDF anexado parece uma captura de tela')]
    g = app.agrupar_alertas(lista)
    assert [(x['regra'], x['gravidade'], len(x['itens'])) for x in g] == [('R18', 'erro', 2), ('R04', 'erro', 1), ('R18', 'atencao', 1)]   # na ordem em que aparecem
    assert g[0]['comum'] == 'O comprovante guardado é do formato que a Secretaria recusou (faixa por cima da página e só as primeiras páginas)'
    assert [t for _, t in g[0]['itens']] == ['pesquisa 1 (EMPRESA ALFA LTDA)', 'pesquisa 2 (BETA COMERCIO SA)']   # cada um fica só com o que é dele
    assert g[1]['comum'] == '' and g[1]['itens'][0][1] == 'valor no plano acima da média'                       # ponto sozinho: o texto inteiro
    # o final igual só conta a partir do começo de uma palavra, e só quando é comprido (é a explicação da regra, não uma coincidência)
    x = app.agrupar_alertas([A(regra='X', gravidade='erro', item='', mensagem='abc ' + 'final que se repete e é longo o bastante para contar'),
                             A(regra='X', gravidade='erro', item='', mensagem='xyzabc ' + 'final que se repete e é longo o bastante para contar')])
    assert x[0]['comum'].startswith('Final que se repete') and [t for _, t in x[0]['itens']] == ['abc', 'xyzabc']
    curto = app.agrupar_alertas([A(regra='Y', gravidade='erro', item='', mensagem='falta o CNPJ'), A(regra='Y', gravidade='erro', item='', mensagem='sem o CNPJ')])
    assert curto[0]['comum'] == '' and [t for _, t in curto[0]['itens']] == ['falta o CNPJ', 'sem o CNPJ']


def test_projeto_com_menu_no_alto_situacao_regua_e_baixar(cliente):
    pid = _novo(cliente)
    pag = cliente.get(f'/p/{pid}').text
    assert 'class="topo"' in pag and 'class="marca__simbolo"' in pag and 'rel="icon"' in pag and 'lombada' not in pag   # menu no alto e o símbolo (também na aba)
    menu = pag[pag.index('<nav class="menu"'):pag.index('</nav>', pag.index('<nav class="menu"'))]
    assert '<nav class="subnav"' not in menu and pag.index('class="regua"') < pag.index('<nav class="subnav"')    # as abas do projeto ficam embaixo da régua
    assert 'carimbo--neutro' in pag and 'Em montagem' in pag                                                      # plano vazio
    assert 'class="regua"' in pag and 'O total do plano é 0,0% do teto' in pag
    assert 'Outros formatos' in pag and f'href="/p/{pid}/planilhas-pdf"' in pag and f'href="/p/{pid}/exportar"' in pag
    assert 'A faixa do alto diz a quantidade' not in pag                                                         # texto do comprovante antigo
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'rh', 'nome': 'Educador social', 'horas_mes': '120', 'meses': '12'})
    pag = cliente.get(f'/p/{pid}').text
    assert 'carimbo--erro' in pag and 'Pendente' in pag and 'class="regra-bloco regra-bloco--erro"' in pag      # cargo sem pesquisas: pendências, por regra
    assert 'Baixe o pacote para a Secretaria' in pag and 'Exporte o Excel' not in pag and 'trilha-resumo' in pag


def test_telas_do_item_com_o_anterior_e_o_seguinte(cliente):
    pid = _novo(cliente)
    for nome in ('Educador social', 'Cozinheira'):
        cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'rh', 'nome': nome, 'horas_mes': '120', 'meses': '12'})
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'material', 'nome': 'Alimentação', 'regra': 'mercado', 'meses': '12'})
    pag = cliente.get(f'/p/{pid}/rh/2').text
    viz = re.search(r'<nav class="vizinhos".*?</nav>', pag, re.S).group(0)
    assert f'href="/p/{pid}/rh/1" rel="prev"' in viz and f'href="/p/{pid}/mat/3" rel="next"' in viz and 'Item 2 de 3 do plano' in viz
    pag = cliente.get(f'/p/{pid}/rh/1').text
    assert 'rel="prev"' not in pag and 'rel="next"' in pag
    assert '<nav class="vizinhos"' not in cliente.get(f'/p/{pid}/cnpjs').text


def test_pagina_inicial_com_uma_pasta_por_projeto(cliente):
    pid = _novo(cliente)
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'rh', 'nome': 'Educador social', 'horas_mes': '120', 'meses': '12'})
    pag = cliente.get('/').text
    assert f'<a href="/p/{pid}">T</a>' in pag and 'class="pasta"' in pag and 'carimbo--mini' in pag and 'regua__trilho' in pag
    assert 'pendência(s)' in pag and 'Começar um projeto novo' in pag and 'href="#novo-projeto"' in pag and 'id="novo-projeto" data-focar' in pag
    assert 'GEMINI_PASSO_A_PASSO' not in pag and ('href="/ia">Como ligar a IA' in pag or 'href="/ia">Ver o uso de hoje' in pag)   # o passo a passo fica na tela da IA


def test_atalho_ctrl_s_abrir_um_item_por_vez_e_paleta(cliente):
    pid = _novo(cliente)
    cliente.post(f'/p/{pid}/rubrica', data={'tipo': 'rh', 'nome': 'Educador social', 'horas_mes': '120', 'meses': '12'})
    pag = cliente.get(f'/p/{pid}/rh/1').text
    assert "'Ctrl+S'" in pag and "(e.key || '').toLowerCase() !== 's'" in pag and 'class="barra-salvar"' in pag
    assert "o.closest('.itens') === lista" in pag and "classList.add('is-alterado')" in pag                    # um item aberto por vez; item mexido fica marcado
    css = pag[pag.index('<style>'):pag.index('</style>')]
    assert css.count('--cor-primaria: #3d46b0') == 1 and css.count('--cor-primaria:') == 2                       # índigo, com um valor em cada tema
    for fora in ('--cor-destaque', '--cor-lombada', 'Bahnschrift', 'carimbar', '--cor-grade'):                      # o visual enfeitado de 28/11 saiu
        assert fora not in css, fora
    assert css.count('content: "▸"') == 0 and '.detalhe > summary::after' in css                               # uma só seta, desenhada pelo CSS


def test_aviso_de_sistema_atualizado_com_ele_aberto(cliente, monkeypatch):
    """Caso de 30/11/2026: o sistema foi atualizado com o iniciar.bat aberto; as telas novas apareceram (elas se atualizam sozinhas), mas as
    rotas novas não existiam — as fotos não apareciam. Agora todas as telas avisam para reabrir o sistema."""
    import app
    assert 'foi atualizado enquanto estava aberto' not in cliente.get('/').text
    monkeypatch.setattr(app, '_CODIGO_CARREGADO', 0.0)                 # como se o código no disco fosse mais novo do que o carregado
    monkeypatch.setattr(app, '_CONFERIDO_EM', [0.0, False])
    pag = cliente.get('/').text
    assert 'foi atualizado enquanto estava aberto' in pag and 'feche a janela preta do sistema (iniciar.bat) e abra de novo' in pag
    assert "t.indexOf('\"detail\"')" in pag                              # o visor também explica, quando a rota das imagens não existe
