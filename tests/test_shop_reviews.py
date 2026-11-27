import json
import unittest
from unittest.mock import patch

from ai_neo.social_world.reviews import make_review


class ShopReviewTests(unittest.TestCase):
    def review(self, *, item=None, wallet=None, traits=None, profile=None, recent=(), quality=80, wait=20, rating=4):
        return make_review(
            dict(name='Hủ tiếu', charged_price=11, place=2, hunger=40) | (item or {}),
            dict(salary=30, balance=100, debt=0, hunger=70, spirit=30) | (wallet or {}),
            dict(sociability=60, patience=90, frugality=30, curiosity=30) | (traits or {}),
            profile or {}, quality, wait, rating, 10, recent,
        )

    def test_same_wait_and_price_depend_on_customer_patience_and_budget(self):
        satisfied=self.review(wait=45)
        impatient=self.review(wait=45, traits={'patience':10})
        frugal=self.review(traits={'frugality':100})
        in_debt=self.review(wallet={'debt':20,'balance':15})
        self.assertEqual(json.loads(satisfied['feedback_json'])['issues'],[])
        self.assertEqual(json.loads(impatient['feedback_json'])['issues'],['wait'])
        self.assertEqual(json.loads(frugal['feedback_json'])['issues'],['value'])
        self.assertEqual(json.loads(in_debt['feedback_json'])['issues'],['value'])
        self.assertIn('45 giây',impatient['review_text'])
        self.assertIn('11 xu',frugal['review_text'])
        self.assertNotIn('mặn',self.review(quality=30,rating=2)['review_text'])

    def test_recent_experience_changes_wording_and_curiosity_requests_new_choice(self):
        # Even a repeatable random selection must not keep returning the most
        # recent opening when alternatives are available.
        with patch('ai_neo.social_world.reviews.RNG.choice',side_effect=lambda items:items[0]):
            first=self.review()
            second=self.review(recent=[dict(item_name='Hủ tiếu',**first)])
            self.assertNotEqual(first['review_text'],second['review_text'])
            curious=self.review(traits={'curiosity':90},recent=[dict(item_name='Hủ tiếu',**first),dict(item_name='Hủ tiếu',**second)])
        self.assertEqual(json.loads(curious['feedback_json'])['issues'],['menu'])
        self.assertEqual(curious['complaint'],'')  # An idea is not a negative review.
        self.assertIn('lựa chọn',curious['review_text'])

    def test_ride_review_does_not_describe_food_or_claim_unmeasured_faults(self):
        for quality,rating in ((30,2),(90,4)):
            review=self.review(item={'name':'Vé xe điện đụng','place':3,'hunger':0},quality=quality,rating=rating)
            self.assertIn('xe điện đụng',review['review_text'])
            for word in ('khẩu vị','nước dùng','ăn uống','xe hỏng'):
                self.assertNotIn(word,review['review_text'])
            self.assertLessEqual(len(review['bubble']),180)
            self.assertIn(review['bubble'],review['review_text'])

    def test_personal_style_and_needs_change_review_without_reading_profile_aloud(self):
        quiet=self.review(profile={'personality':'Trầm lắng','speaking_style':'ít lời'})
        hungry=self.review(profile={'personality':'Cởi mở'},traits={'sociability':90})
        self.assertNotIn('Đang đói',quiet['review_text'])
        self.assertIn('Đang đói',hungry['review_text'])
        self.assertNotIn('Tính cách',hungry['review_text'])
