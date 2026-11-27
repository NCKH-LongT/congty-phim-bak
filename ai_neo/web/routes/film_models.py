"""Authenticated film model configuration pages."""

import re

from ai_neo.views.film_models import film_models_page
from ai_neo.web.validation import InvalidRequest


BASE = re.compile(r"/companies/([0-9a-f-]{36})/film-models/?")
CREATE = re.compile(r"/companies/([0-9a-f-]{36})/film-models/profiles")
UPDATE = re.compile(r"/companies/([0-9a-f-]{36})/film-models/profiles/([0-9a-f-]{36})")
ASSIGN = re.compile(r"/companies/([0-9a-f-]{36})/film-models/assign")


class FilmModelRoutes:
    def read_film_models(self, user):
        match = BASE.fullmatch(self.path_only)
        if not match:
            return False
        if not user:
            self.redirect('/login')
            return True
        store = self.server.store
        company, _ = store.company(user['id'], match[1])
        self.html(film_models_page(user,store.companies(user['id']),company,
                                   store.film_model_profiles(user['id'],match[1]),self.csrf))
        return True

    def write_film_models(self, user, form):
        path = self.path_only
        create, update, assign = CREATE.fullmatch(path), UPDATE.fullmatch(path), ASSIGN.fullmatch(path)
        match = create or update or assign
        if not match:
            return False
        if not user or user['role'] != 'admin':
            from ai_neo.errors import NotFound
            raise NotFound
        store = self.server.store
        company_id = match[1]
        try:
            if create:
                store.save_film_model_profile(user['id'],company_id,form.get('provider',''),
                    form.get('name',''),form.get('model_name',''),form.get('base_url',''),
                    form.get('price_usd',''),api_key=form.get('api_key',''),
                    confirmed=form.get('confirmed')=='1',enabled=form.get('enabled')=='1')
            elif update:
                store.update_film_model_profile(user['id'],company_id,update[2],form.get('price_usd',''),
                    api_key=form.get('api_key',''),clear_key=form.get('clear_key')=='1',
                    confirmed=form.get('confirmed')=='1',enabled=form.get('enabled')=='1')
            else:
                store.assign_film_model_profile(user['id'],company_id,form.get('step_key',''),form.get('profile_id',''))
        except ValueError as error:
            raise InvalidRequest(str(error)) from error
        self.redirect(f'/companies/{company_id}/film-models')
        return True
