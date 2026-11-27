"""Metas e indicadores do Plano de Trabalho (diligência da SEJC de 26/11/2026: "o item 9 não apresenta os indicadores que deverão ser
apurados com base nas metas estabelecidas no item anterior (8. METAS)"; o Guia de Emendas da SMDHC pede o mesmo, com meios de verificação).
A OSC registra cada meta com o indicador e o meio de verificação; o sistema confere (R21) e leva a tabela para a planilha."""
from test_v07 import cliente, _novo   # noqa: F401


def test_metas_com_indicador_e_meio_de_verificacao(cliente):
    from orcamento import db, pacote
    from orcamento.calculo import verificar
    pid = _novo(cliente)
    assert 'Metas e indicadores' in cliente.get(f'/p/{pid}').text                       # na navegação do projeto
    assert [a for a in verificar(db.carregar(pid)[0]) if a.regra == 'R21' and a.gravidade == 'info']   # ainda sem metas: só o lembrete
    pag = cliente.get(f'/p/{pid}/metas').text
    assert 'name="meta_2"' in pag and 'name="meta_3"' not in pag                        # 3 linhas em branco para metas novas
    dados = {'n': '3', 'meta_0': 'Realizar 12 oficinas de direitos humanos com 25 participantes cada', 'tipo_0': 'quantitativa',
             'indicador_0': 'Número de oficinas realizadas e de participantes por oficina', 'meio_0': 'Listas de presença e registro fotográfico',
             'meta_1': 'Ampliar o conhecimento dos participantes sobre seus direitos', 'tipo_1': 'qualitativa', 'indicador_1': '', 'meio_1': '',
             'meta_2': '   '}
    r = cliente.post(f'/p/{pid}/metas', data=dados)
    assert '2 meta(s) salva(s). Falta o indicador ou o meio de verificação nas metas 2.' in r.text
    p = db.carregar(pid)[0]
    assert [(m.tipo, bool(m.indicador)) for m in p.metas] == [('quantitativa', True), ('qualitativa', False)]
    al = {(a.regra, a.gravidade, a.mensagem[:7]) for a in verificar(p) if a.regra == 'R21'}
    assert al == {('R21', 'erro', 'meta 2 '), ('R21', 'atencao', 'meta 2 ')}             # a meta 1 está completa
    assert 'Falta o indicador' in r.text and 'Falta o meio de verificação' in r.text
    # a tabela vai para a planilha
    ws = pacote.montar_planilha(p)['Metas e indicadores']
    assert [ws[f'{c}4'].value for c in 'ABCDE'] == [1, 'Realizar 12 oficinas de direitos humanos com 25 participantes cada', 'Quantitativa',
                                                    'Número de oficinas realizadas e de participantes por oficina', 'Listas de presença e registro fotográfico']
    assert ws['B5'].value == 'Ampliar o conhecimento dos participantes sobre seus direitos' and ws['C5'].value == 'Qualitativa'
    # completar a meta 2 e excluir a 1
    dados.update({'indicador_1': 'Percentual de participantes que relatam ter aprendido sobre direitos', 'meio_1': 'Formulários de avaliação',
                  'excluir_0': '1'})
    r = cliente.post(f'/p/{pid}/metas', data=dados)
    p = db.carregar(pid)[0]
    assert [m.meta for m in p.metas] == ['Ampliar o conhecimento dos participantes sobre seus direitos'] and 'Todas com indicador' in r.text
    assert not [a for a in verificar(p) if a.regra == 'R21']
    assert 'Metas e indicadores' not in pacote.montar_planilha(db.carregar(_novo(cliente))[0]).sheetnames   # projeto sem metas: sem a aba
