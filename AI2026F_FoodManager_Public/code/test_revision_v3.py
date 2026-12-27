import unittest
from pathlib import Path
from menu_search import load_json, build_problem, compare
from app import FoodManager
import tempfile

ROOT=Path(__file__).resolve().parents[1]
class TestSourceQuantities(unittest.TestCase):
    def setUp(self):
        self.book=load_json(ROOT/'input/recipes.json')
        self.byid={r['recipe_id']:r for r in self.book['recipes']}
    def ingredient(self,rid,code):
        return next(i for i in self.byid[rid]['ingredients'] if i['food_code']==code)
    def test_source_quantities(self):
        self.assertEqual(len(self.book['recipes']),25)
        s=self.ingredient('R005','shrimp')
        self.assertEqual((s['quantity'],s['unit']),(8,'尾'))
        self.assertIn('8–10',s['source_amount'])
        self.assertIn('下限 8 尾',s['source_amount'])
        s=self.ingredient('R006','shrimp_weight')
        self.assertEqual((s['quantity'],s['unit']),(50,'克'))
        self.assertIn('金針菇',self.byid['R006']['unquantified_ingredients'])
        self.assertEqual(self.ingredient('R008','lime')['quantity'],4)
        self.assertEqual(self.ingredient('R008','self_raising_flour')['quantity'],300)
        self.assertEqual(self.ingredient('R007','milk')['quantity'],200)
        self.assertFalse(any(i['unit']=='份' and i['food_code'] in {'wheat_flour','milk','sugar','shrimp','cooking_oil'} for r in self.book['recipes'] for i in r['ingredients']))
    def test_r005_and_r006_stock_matching(self):
        # Use the actual recipe quantities and synthetic eligible stock (do not
        # fabricate a tofu shelf-life rule in the application).
        for rid in ('R005','R006'):
            recipe=self.byid[rid]
            items=[]
            for n,i in enumerate(recipe['ingredients']):
                items.append({'id':str(n),'food_code':i['food_code'],
                              'food':self.book['unit_catalog'][i['food_code']]['name'],
                              'quantity':i['quantity'],'unit':i['unit'],'remaining_days':3})
            p=build_problem({'items':items,'as_of':'2026-12-27'},
                            {**self.book,'recipes':[recipe]},
                            {'days':1,'allow_purchase':False})
            result=compare(p)['results'][0]
            self.assertEqual(result['status'],'ok')
            self.assertEqual(result['purchase_cost'],0)
            if rid=='R006':
                self.assertEqual(self.ingredient(rid,'tofu')['unit'],'份')
                self.assertIn('1 盒',self.ingredient(rid,'tofu')['source_amount'])
                self.assertTrue(any(x['food_code']=='tofu' and x['quantity']==1
                                    for x in result['menu'][0]['used']))
                self.assertNotIn('tofu_box',self.book['unit_catalog'])
                # Unknown expiry remains excluded by the unchanged rule.
                for item in items:
                    if item['food_code']=='tofu':item['remaining_days']=None
                p=build_problem({'items':items,'as_of':'2026-12-27'},
                                {**self.book,'recipes':[recipe]},
                                {'days':1,'allow_purchase':False})
                self.assertEqual(compare(p)['results'][0]['status'],'no_solution')
        with tempfile.TemporaryDirectory() as tmp:
            m=FoodManager(data_dir=tmp)
            self.assertEqual(m.normalize_food('豆腐'),('tofu','豆腐'))
            self.assertEqual(m.normalize_food('盒裝豆腐'),('tofu','豆腐'))
            self.assertEqual(m.meta()['rule_count'],24)

    def test_variants_and_quantity_units(self):
        p=build_problem({'items':[],'as_of':'2026-12-27'},self.book,{'days':1,'excluded_food_codes':['shrimp']})
        self.assertTrue({'R005','R006'}.isdisjoint({r.recipe_id for r in p.recipes}))
        p=build_problem({'items':[],'as_of':'2026-12-27'},self.book,{'days':1,'required_tags':['meat']})
        r=next(r for r in p.recipes if r.recipe_id=='R006')
        self.assertIn('金針菇',r.planning_note)
        self.assertEqual(p.cost_factors['shrimp_weight'],2)
        self.assertEqual(p.cost_factors['shrimp'],200)
        self.assertTrue(compare(p)['optimal_baseline_agreement'])
if __name__=='__main__':unittest.main()
