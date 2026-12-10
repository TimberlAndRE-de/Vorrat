"""Synthetic production-session benchmark; never opens existing application data."""
import json,os,platform,resource,statistics,sys,time,tracemalloc,uuid
from datetime import date,timedelta
from pathlib import Path
from sqlalchemy import create_engine,event,insert
from sqlalchemy.orm import Session
from app.db import Base
from app.models import Product,StockEntry,AppSettings,HouseholdActivity,NotificationState,NotificationEvent
from app.routers.stock import _query_stock
from app.routers.activity import list_activity
from app import notifications

REPORT={'python':platform.python_version(),'sqlite':__import__('sqlite3').sqlite_version,'platform':platform.platform(),'visible_cpus':os.cpu_count(),'autoflush':False,'cases':[]}
TODAY=date(2032,2,20)
notifications.today=lambda:TODAY
for count in [100,1000,5000]:
 engine=create_engine('sqlite://');Base.metadata.create_all(engine)
 with Session(engine,autoflush=False) as db:
  products=[Product(name=f'Synthetic {i:04}',product_uuid=str(uuid.UUID(int=i+1)),low_stock_threshold=10) for i in range(count//5)]
  db.add_all(products);db.flush()
  db.add_all([StockEntry(product_id=products[i//5].id,batch_uuid=str(uuid.UUID(int=100000+i)),amount=1,best_before_date=TODAY+timedelta(days=2)) for i in range(count)])
  db.add(AppSettings(id=1,notifications_enabled=True))
  db.add_all([HouseholdActivity(occurred_at=1800000000000000+i,kind='stock_added',actor_id=None,actor_name=None,product_id=products[i%len(products)].id,product_uuid=products[i%len(products)].product_uuid,product_name='Synthetic',quantity=1,unit='pcs',before={},after={},operation_id='synthetic-'+str(i),source='maintenance') for i in range(count*2)])
  db.execute(insert(NotificationEvent),[dict(event_id=uuid.UUID(int=200000+i).hex,kind='expired',created_at=1,active=False,payload={}) for i in range(count*2)])
  db.execute(insert(NotificationState),[dict(key='expired:retired-'+str(i),criteria='old',active=False,event_id=uuid.UUID(int=200000+i).hex) for i in range(count*2)])
  db.commit()
 sql=[];loaded=[];lock=[None]
 def statement(conn,cursor,stmt,params,context,many):
  sql.append((stmt,len(params) if many else 1))
  if stmt.strip().upper()=='BEGIN IMMEDIATE':lock[0]=time.perf_counter()
 def load(item,context):loaded.append(item.id)
 event.listen(engine,'before_cursor_execute',statement);event.listen(StockEntry,'load',load)
 def measure(name,action):
  sql.clear();loaded.clear();lock[0]=None;tracemalloc.start();started=time.perf_counter()
  with Session(engine,autoflush=False) as db:result=action(db)
  ended=time.perf_counter();peak=tracemalloc.get_traced_memory()[1];tracemalloc.stop()
  value={'name':name,'seconds':round(ended-started,6),'sql_calls':len(sql),'sql_parameter_sets':sum(n for _,n in sql),'loaded_stock_rows':len(loaded),'python_peak_bytes':peak}
  if isinstance(result,list):value['returned']=len(result)
  if lock[0] is not None:value['writer_reservation_seconds']=round(ended-lock[0],6)
  return value
 repeated=[measure('stock_limit_25',lambda db:_query_stock(db,limit=25)) for _ in range(3)]
 values=[repeated[-1]|{'seconds_median_3':statistics.median(r['seconds'] for r in repeated)},measure('stock_full',lambda db:_query_stock(db)),measure('activity_page_30',lambda db:list_activity(db=db,limit=30,cursor=None,actor_id=None,kind=None,product_id=None)),measure('activity_product_page_30',lambda db:list_activity(db=db,limit=30,cursor=None,actor_id=None,kind=None,product_id=None,product_uuid=uuid.UUID(int=1)))]
 values.extend([measure('notifications_cold',notifications.synchronize),measure('notifications_unchanged',notifications.synchronize)])
 with Session(engine,autoflush=False) as db:db.get(AppSettings,1).expiring_soon_days=4;db.commit()
 values.append(measure('notifications_horizon_changed',notifications.synchronize))
 with engine.connect() as db:
  plans={key:[list(row) for row in db.exec_driver_sql(query)] for key,query in {
    'stock_product':'EXPLAIN QUERY PLAN SELECT * FROM stock_entries WHERE product_id=1',
    'activity_product':"EXPLAIN QUERY PLAN SELECT * FROM household_activity WHERE product_uuid='00000000-0000-0000-0000-000000000001' ORDER BY occurred_at DESC,id DESC LIMIT 30",
    'notification_state':"EXPLAIN QUERY PLAN SELECT * FROM notification_states WHERE active IS 1 OR key IN ('expiring:synthetic')"}.items()}
  allocated=db.exec_driver_sql('PRAGMA page_count').scalar()*db.exec_driver_sql('PRAGMA page_size').scalar()
  index_sizes={name:size for name,size in db.exec_driver_sql("SELECT name,sum(pgsize) FROM dbstat WHERE name IN ('ix_stock_entries_product_id','ix_notification_states_active','ix_activity_product_lifetime_time') GROUP BY name")}
 REPORT['cases'].append({'batches':count,'products':count//5,'activity_rows':count*2,'retired_notification_states':count*2,'measurements':values,'query_plans':plans,'sqlite_allocated_bytes':allocated,'target_index_bytes':index_sizes,'process_peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
 event.remove(StockEntry,'load',load);engine.dispose()
Path(sys.argv[1]).write_text(json.dumps(REPORT,indent=2)+'\n')
print(json.dumps(REPORT))
