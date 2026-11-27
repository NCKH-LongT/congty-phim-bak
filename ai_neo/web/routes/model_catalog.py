"""Global admin catalog and company activation, behind shared session/CSRF gates."""
import re
import sqlite3
from ai_neo.web.validation import InvalidRequest
from ai_neo.views.model_catalog import admin_catalog_page


class ModelCatalogRoutes:
    def read_model_catalog(self,user):
        if self.path_only!='/admin/models': return False
        if not user:
            self.redirect('/login');return True
        store=self.server.store
        items=store.model_catalog(user['id'])
        self.html(admin_catalog_page(user,store.companies(user['id']),items,self.csrf))
        return True

    def write_model_catalog(self,user,form):
        admin=re.fullmatch(r'/admin/models(?:/([\w-]+))?',self.path_only)
        install=re.fullmatch(r'/companies/([\w-]+)/models/catalog/([\w-]+)',self.path_only)
        toggle=re.fullmatch(r'/companies/([\w-]+)/models/([\w-]+)/activation',self.path_only)
        if not (admin or install or toggle): return False
        store=self.server.store
        try:
            if admin:
                store.save_catalog_model(user['id'],form,admin[1]);target='/admin/models'
            elif install:
                mid=store.install_catalog_model(user['id'],install[1],install[2],form.get('api_key',''),form.get('enabled')=='1')
                target=f'/companies/{install[1]}/settings#model-{mid}'
            else:
                store.set_model_enabled(user['id'],toggle[1],toggle[2],form.get('enabled')=='1')
                target=f'/companies/{toggle[1]}/settings#model-{toggle[2]}'
        except (ValueError,sqlite3.IntegrityError) as error:
            raise InvalidRequest(str(error) if isinstance(error,ValueError) else 'Model đã có trong catalog.')
        self.redirect(target);return True
