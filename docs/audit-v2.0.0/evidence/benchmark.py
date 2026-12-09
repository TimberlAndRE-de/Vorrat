"""Synthetic CPU/SQLite benchmark inside the exact-baseline image, no network."""
import json
import os
import platform
import resource
import statistics
import time
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session
from app.db import Base
from app.models import Product, StockEntry, AppSettings, HouseholdActivity
from app.routers.stock import _query_stock
from app.routers.activity import list_activity
from app import notifications


def main():
    report={'platform':platform.platform(),'python':platform.python_version(),
            'cpu_visible':os.cpu_count(),'sqlite':__import__('sqlite3').sqlite_version,'cases':[]}
    for count in (100,1000,5000):
        engine=create_engine('sqlite://')
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            products=[Product(name=f'Synthetic {i:04}',barcode=f'AUDIT-{i}',low_stock_threshold=10) for i in range(count//5)]
            db.add_all(products);db.flush()
            db.add_all([StockEntry(product_id=products[i//5].id,amount=1,best_before_date=date.today()+timedelta(days=2)) for i in range(count)])
            db.add(AppSettings(id=1,notifications_enabled=True))
            db.add_all([HouseholdActivity(occurred_at=1800000000000000+i,kind='stock_added',actor_id=None,actor_name=None,
                product_name='Synthetic',quantity=1,unit='pcs',before={},after={},operation_id='synthetic',source='maintenance') for i in range(count*2)])
            db.commit()
        sql=[];loaded=[]
        def statement(*args):sql.append(args[2])
        def load(item,context):loaded.append(1)
        event.listen(engine,'before_cursor_execute',statement)
        event.listen(StockEntry,'load',load)
        def measure(name,action):
            sql.clear();loaded.clear();started=time.perf_counter()
            with Session(engine) as db:result=action(db)
            elapsed=time.perf_counter()-started
            data={'name':name,'seconds':round(elapsed,6),'sql_count':len(sql),'loaded_stock_rows':len(loaded)}
            if isinstance(result,list):data['returned']=len(result)
            if name=='stock_limit_25':
                data['stock_select_has_limit']=any('LIMIT' in s.upper() for s in sql if 'FROM stock_entries' in s)
            return data
        measurements=[]
        for i in range(3):measurements.append(measure('stock_limit_25',lambda db:_query_stock(db,limit=25)))
        limited=measurements[-1] | {'seconds_median_3':round(statistics.median(x['seconds'] for x in measurements),6)}
        full=measure('stock_full',lambda db:_query_stock(db))
        search=measure('stock_search_limit_25',lambda db:_query_stock(db,search='Synthetic 0001',limit=25))
        history=measure('activity_page_30',lambda db:list_activity(db=db,limit=30,cursor=None,actor_id=None,kind=None,product_id=None))
        cold=measure('notifications_cold',notifications.synchronize)
        warm=measure('notifications_unchanged',notifications.synchronize)
        with Session(engine) as db:
            db.get(AppSettings,1).expiring_soon_days=4;db.commit()
        changed=measure('notifications_horizon_changed',notifications.synchronize)
        with engine.connect() as db:
            allocated=db.exec_driver_sql('PRAGMA page_count').scalar()*db.exec_driver_sql('PRAGMA page_size').scalar()
            plans={name:[list(row) for row in db.exec_driver_sql(query)] for name,query in {
                'stock_product':'EXPLAIN QUERY PLAN SELECT * FROM stock_entries WHERE product_id=1',
                'activity_page':'EXPLAIN QUERY PLAN SELECT * FROM household_activity ORDER BY occurred_at DESC,id DESC LIMIT 30'}.items()}
        event.remove(StockEntry,'load',load)
        report['cases'].append({'batches':count,'products':count//5,'activity_rows':count*2,
            'measurements':[limited,full,search,history,cold,warm,changed],'query_plans':plans,
            'sqlite_allocated_bytes_after_two_episodes':allocated,
            'process_peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
        engine.dispose()
    Path('/audit/evidence/benchmarks.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))


if __name__=='__main__':main()
