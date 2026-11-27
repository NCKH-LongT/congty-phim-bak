"""Grounded visit reviews, shared by the receipt, speech bubbles and shopkeeper.

Reviews use simulated experience and personality without a paid model call or a
network request in the economy transaction. They never invent a sensory defect
(saltiness, stale ingredients, broken cars) that the simulation did not measure.
"""

import json

from .common import RNG


ISSUE_LABELS = {
    'wait': 'Phục vụ chậm', 'quality': 'Chất lượng cần cải thiện',
    'value': 'Giá chưa hợp túi tiền', 'menu': 'Muốn thêm lựa chọn',
}


def _choose(options, recent):
    fresh = [text for text in options if not any(text in old for old in recent)]
    return RNG.choice(fresh or options)


def make_review(item, wallet, traits, profile, quality, wait, rating, uplift, recent=(), *, recent_lines=()):
    """Return persistent feedback plus short, complete sentences for bubbles."""
    name, price, place = item['name'], item['charged_price'], item['place']
    play = place == 3
    activity = name.removeprefix('Vé ').lower()
    serving = ('Ly', 'Tô', 'Tô', 'Lượt')[place]
    slow = wait > 20 + traits['patience']
    poor = quality < 70
    costly = (traits['frugality'] >= 65 and price >= max(4, wallet['salary'] * .35)
              or price >= max(4, wallet['balance'] * .5) and wallet['debt'] > 0)
    repeat_visits = sum(r['item_name'] == name for r in recent)
    wants_choice = traits['curiosity'] >= 70 and repeat_visits >= 2
    issues = [key for key, applies in (
        ('wait', slow), ('quality', poor), ('value', costly), ('menu', wants_choice)) if applies]
    previous = [r.get('review_text', '') for r in recent] + list(recent_lines)
    # A restrained speaker avoids the enthusiastic wording of an outgoing one.
    style = (profile.get('personality', '') + ' ' + profile.get('speaking_style', '')).casefold()
    quiet = traits['sociability'] < 40 or any(word in style for word in ('trầm', 'ít lời', 'ngắn gọn'))
    if poor:
        openings = ([f'Lượt {activity} lần này chưa vui như mình mong đợi.',
                     f'Mình thấy lượt {activity} này chỉ tạm được.'] if play else
                    [f'{name} hôm nay chưa vừa miệng mình lắm.',
                     f'Mình thấy {name.lower()} lần này chỉ ở mức tạm được.',
                     f'Ăn uống thì tùy gu, nhưng {name.lower()} lần này chưa thuyết phục mình.'])
    else:
        openings = ([f'Chơi {activity} xong thấy thư giãn hơn.',
                     f'Lượt {activity} này chơi khá vui đấy.'] if play else
                    [f'{name} hôm nay hợp khẩu vị mình.',
                     f'Mình khá thích {name.lower()} lần này.',
                     f'{serving} {name.lower()} này vừa ý mình đấy.'])
        if not quiet and traits['sociability'] >= 65:
            openings.append(f'{activity.capitalize()} hợp gu quá, mình muốn rủ đồng nghiệp ghé cùng!')
    first = _choose(openings, previous)
    details = []
    if slow:
        details.append(_choose([
            f'Đợi {wait} giây thì hơi lâu với mình; quán sắp xếp lượt nhanh hơn giúp nhé.',
            f'Mình phải chờ {wait} giây, hơi sốt ruột. Mong quán rút ngắn thời gian đợi.',
        ], previous))
    if poor:
        subject = ('vị trà', 'nước dùng', 'nước dùng', 'trải nghiệm lái xe')[place]
        details.append(_choose([
            f'Với {price} xu, mình mong {subject} được chăm chút hơn.',
            f'Quán xem lại {subject} nhé, mình muốn lần sau thử lại rồi đánh giá tiếp.',
        ], previous))
    if costly:
        details.append(_choose([
            f'{price} xu hơi nặng túi mình; có lựa chọn rẻ hơn thì mình dễ ghé thường xuyên.',
            f'Mình đang giữ tiền, nên mức {price} xu còn hơi cao. Quán cân nhắc giảm giá nhé.',
        ], previous))
    if wants_choice:
        details.append(_choose([
            'Mấy lần rồi mình chọn món này, quán thêm một lựa chọn mới để đổi vị nhé.' if not play
            else 'Mình chơi mấy lần rồi, khu này có thêm trò khác để đổi không khí thì hay.',
            'Chất lượng vẫn là chính, nhưng mình cũng muốn thử một lựa chọn mới ở đây.',
        ], previous))
    if not issues:
        details.append(_choose([
            f'Chờ {wait} giây vẫn trong mức mình thấy thoải mái, giá {price} xu cũng ổn.',
            f'{price} xu cho lần này là ổn với mình; thời gian đợi {wait} giây chấp nhận được.',
        ], previous))
        if not quiet:
            if wallet['hunger'] >= 45 and item['hunger'] > 0:
                details.append('Đang đói nên ăn uống xong thấy dễ chịu hơn, quán giữ chất lượng này nhé.')
            elif wallet['spirit'] < 50 and uplift > 0:
                details.append('Đầu óc đang căng mà nghỉ một lượt thấy nhẹ hơn, cảm ơn quán nhé.')
            else:
                details.append('Lần sau mình sẽ cân nhắc quay lại, mong quán giữ chất lượng đều nhé.')

    # A receipt may mention several issues; a bubble shows the main point without
    # clipping a Vietnamese sentence in the middle.
    text = ' '.join([first, *details])
    bubble = first + ' ' + details[0]
    if len(bubble) > 180:
        bubble = details[0] if issues else first
    if slow:
        reply = f'Mình thấy bạn đã chờ {wait} giây. Mình sẽ xem lại lượt phục vụ để bớt dồn khách nhé.'
    elif poor:
        reply = f'Cảm ơn bạn nói rõ về {name.lower()}. Mình sẽ cân nhắc đầu tư cải thiện chất lượng trước lượt sau.'
    elif costly:
        reply = f'Ừ, {price} xu vẫn cần cân nhắc khi tiết kiệm. Mình sẽ xem khả năng giảm giá cho khách nhé.'
    elif wants_choice:
        reply = 'Bạn muốn đổi món là hợp lý. Mình sẽ xem vốn và thực đơn để cân nhắc thêm lựa chọn.'
    else:
        reply = _choose(['Nghe bạn hài lòng mình vui lắm. Mình sẽ cố giữ chất lượng đều nhé.',
                         'Cảm ơn bạn ghé và nói rõ cảm nhận. Lần sau cứ góp ý với mình nhé.'],
                        [r.get('vendor_reply', '') for r in recent])
    feedback = {'issues': issues, 'hunger_before': wallet['hunger'], 'spirit_before': wallet['spirit'],
                'spirit_change': max(0, min(100, wallet['spirit'] + uplift)) - wallet['spirit'],
                'traits': traits, 'speaking_style': profile.get('speaking_style', '')}
    complaint = next((ISSUE_LABELS[key] for key in issues if key != 'menu'), '')
    return dict(review_text=text, vendor_reply=reply, bubble=bubble,
                complaint=complaint, feedback_json=json.dumps(feedback, ensure_ascii=False))


def receipt_view(row):
    """Recover actual old dialogue when a receipt predates stored reviews."""
    receipt = dict(row)
    lines = json.loads(receipt.pop('lines_json', '[]') or '[]')
    if not receipt.get('review_text'):
        receipt['review_text'] = next((line['text'] for line in lines if line.get('speaker_kind') == 'agent'), '')
    if not receipt.get('vendor_reply'):
        receipt['vendor_reply'] = next((line['text'] for line in lines if line.get('speaker_kind') == 'vendor'), '')
    feedback = json.loads(receipt.pop('feedback_json', '{}'))
    issues = feedback.get('issues', [])
    if not issues and receipt['complaint']:
        issues = [key for key, label in ISSUE_LABELS.items() if label == receipt['complaint']]
        if receipt['complaint'] == 'Chất lượng chưa hợp khẩu vị':
            issues = ['quality']
    receipt['issues'] = issues
    receipt['feedback_labels'] = [ISSUE_LABELS[key] for key in issues if key in ISSUE_LABELS]
    return receipt
