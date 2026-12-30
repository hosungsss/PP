"""Context budget: decisions and constraints survive shortening; limits hold for any input."""
from hypothesis import given, settings
from hypothesis import strategies as st

import context
from secure import refusal

AT = '2026-12-30T01:00:00+00:00'
FILLER = '이 문장은 배경 설명이며 다시 물어보면 알 수 있는 내용입니다. '


def turn(task, *replies):
    return dict(task=task, at=AT, targets=[dict(agent='GPT', id=str(i), reply=r) for i, r in enumerate(replies)])


def texts(ctx):
    return [x['text'] for t in ctx['turns'] for x in [t['question'], *t['replies']]] + [q['text'] for q in ctx['quotes']]


def test_text_within_budget_is_passed_on_unchanged():
    history = [turn('질문 하나. 두 번째 문장.', '답변 하나.\n둘째 줄입니다.')]
    assert texts(context.build(history, '다음')) == ['질문 하나. 두 번째 문장.', '답변 하나.\n둘째 줄입니다.']


def test_decisions_in_the_middle_of_a_long_answer_survive():
    decisions = ['예산은 300만 원으로 확정했습니다.', '개인정보는 반드시 제외해야 합니다.', 'The deadline is 2027-01-15.']
    long = FILLER * 20 + decisions[0] + ' ' + FILLER * 20 + decisions[1] + ' ' + FILLER * 20 + decisions[2] + ' ' + FILLER * 10
    ctx = context.build([turn('계획을 정리해 줘', long)], '이어서', budget=600)
    joined = '\n'.join(texts(ctx))
    assert all(d in joined for d in decisions)
    assert sum(map(len, texts(ctx))) <= 600
    # 같은 예산으로 앞부분만 자르면 세 문장이 모두 사라진다
    assert not any(d in long[:600] for d in decisions)


def test_older_decision_outranks_recent_filler():
    history = [turn('제약: 외부 서버는 사용하지 않기로 결정했습니다.', FILLER * 30), turn('다른 질문', FILLER * 60), turn('또 다른 질문', FILLER * 60)]
    assert '외부 서버는 사용하지 않기로 결정했습니다' in context.prompt('다음', context.build(history, '다음', budget=700))


def test_quoted_passage_is_kept_before_history():
    quote = '이 문단을 기준으로 답해 주세요. ' * 5
    ctx = context.build([turn(FILLER * 60, FILLER * 60)], '> ' + quote + '\n요약해 줘', budget=400)
    assert ctx['quotes'][0]['text'] == quote.strip()


def test_replies_are_never_left_without_their_question():
    history = [turn(f'질문 {i} ' + '가' * 700, f'답변 {i} ' + '나' * 700) for i in range(3)]
    ctx = context.build(history, '현재', budget=6000)
    for size in range(4000, 9900, 450):
        prompt = context.render('다' * size, ctx)
        lines = [line for line in prompt.splitlines() if line.startswith('[') and '문맥' not in line and line != context.CURRENT]
        assert not lines or lines[0].startswith('[질문]')
        assert prompt.endswith('다' * size) and len(prompt) <= context.MAX_PROMPT


def test_context_that_is_harmless_alone_but_not_combined_is_dropped():
    # 앞 조각의 끝과 뒤 조각의 시작이 만나 비밀 형태가 되면 새 질문이 막히지 않게 문맥을 덜어낸다
    ctx = dict(version=1, budget=3000, quotes=[], turns=[dict(at=AT, replies=[], question=dict(text='password:\nabcd1234efgh'))])
    assert refusal('password:\nabcd1234efgh') == 'SENSITIVE'
    assert context.render('안전한 질문', ctx) == '안전한 질문'


def test_token_budget_lowers_the_size():
    history = [turn('질문', FILLER * 60)]
    wide = context.build(history, '다음')
    narrow = context.build(history, '다음', tokens=300)
    assert context.estimate_tokens('\n'.join(texts(narrow))) <= 300 < context.estimate_tokens('\n'.join(texts(wide)))


sentence = st.sampled_from(['예산은 확정입니다. ', '반드시 지켜야 합니다. ', FILLER, 'Short one. ', '줄바꿈\n', '끝없는문장' * 30, '> 인용\n', 'x=1;y=2\n', '…', '3.14 '])
body = st.lists(sentence, max_size=40).map(''.join)


@settings(max_examples=200, deadline=None)
@given(st.lists(st.tuples(body, st.lists(body, max_size=3)), max_size=5), body, st.integers(0, 3000), st.integers(1, 6))
def test_budget_and_prompt_limits_hold_for_any_history(history, task, budget, turns):
    ctx = context.build([turn(q, *r) for q, r in history], task, budget=budget, turns=turns)
    if ctx:
        assert sum(map(len, texts(ctx))) <= budget
        assert len(ctx['turns']) <= turns
    prompt = context.prompt(task[:9000], ctx)
    assert prompt.endswith(task[:9000]) and len(prompt) <= context.MAX_PROMPT


@settings(max_examples=300, deadline=None)
@given(body, st.integers(0, 600))
def test_compress_keeps_original_sentences_in_order(text, limit):
    short, cut = context.compress(text, limit)
    assert len(short) <= max(limit, 0) and cut is (len(text.strip()) > limit)
    position = 0
    for piece in short.rstrip('…').split(context.GAP):
        for part in piece.split():
            found = text.find(part, position)
            assert found >= 0 or part.endswith('…')
            position = max(found, position)
