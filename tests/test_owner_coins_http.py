from uuid import uuid4
from support.http import CompanyCase


class OwnerCoinsHttpTests(CompanyCase):
    def test_hire_http_checks_owner_csrf_and_replay(self):
        _, _, root = self.owner.create_company('Phim thuê', 'liem_movie_v1')
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        cid = root.rsplit('/',1)[1]
        agent = store.agents_all(owner,cid)[0]['id']
        store.record_usage({'company_id':cid}, {'total_tokens':5000})
        fields = dict(agent_id=agent,title='Viết ý tưởng',brief='Bằng tiếng Anh',amount='3',request_id=str(uuid4()))
        self.owner.request('/account/coins')
        outsider = self.visitor('hire-other@example.test')
        self.assertEqual(outsider.post(root+'/coin-hire', **fields)[0],404)
        self.assertEqual(self.owner.post(root+'/coin-hire', **(fields | {'csrf':'bad'}))[0],403)
        status, body, url = self.owner.post(root+'/coin-hire', **fields)
        self.assertEqual(status,200)
        self.assertIn('/tasks/',url)
        self.assertEqual(self.owner.post(root+'/coin-hire', **fields)[2],url)
        self.assertEqual(store.owner_coin_summary(owner)['balance'],2)
        self.assertEqual(self.owner.post(root+'/coin-hire', **(fields | {'request_id':str(uuid4()),'amount':'4'}))[0],400)
