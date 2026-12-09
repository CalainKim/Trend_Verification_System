"""Read the same dated SQLite evidence for the issue card, reactions and questionnaire."""
from contextlib import closing
import hashlib
import json
import sqlite3
from urllib.parse import urlsplit, parse_qs

from monitor_index import DATABASE

from monitor_exploration import explore, quote, DATASETS


def issues(db, params, verify=False):
    out=explore(db,params)
    if not verify: return out
    chosen=out['center']
    if not chosen or not chosen['now']: raise ValueError('선택 기간에 근거가 있는 중심 대상을 선택하세요.')
    center,key,first,last,version=chosen['id'],out['dataset'],out['start'],out['end'],out['version']
    evidence_sql="""SELECT d.*,r.reaction,json_extract(r.evidence,'$[0][1]') a,json_extract(r.evidence,'$[0][2]') b
        FROM scope d JOIN monitor_reactions r ON d.id=r.doc WHERE r.node=? AND d.day>=?
        ORDER BY (r.reaction='mention'),d.day DESC,d.id"""
    from issue_analysis.feature_questions import questionnaire,search,VERSION
    run_id=hashlib.sha256(json.dumps([version,VERSION,'monitor-2',key,first,last,center]).encode()).hexdigest()[:24]
    saved=db.execute('SELECT result FROM monitor_verifications WHERE id=?',(run_id,)).fetchone()
    if saved: return json.loads(saved[0])
    label=chosen['label']
    details=[label]
    if center=='textile.waffle': details+=['와플','짜임','조직','요철','질감']
    if center=='tops.detail.ringer': details+=['배색','목둘레','소매','테두리']
    qs=questionnaire(label,'QT1' if chosen['kind']=='textile' else 'QD1',details)
    if center not in ('textile.waffle','tops.detail.ringer'):
        qs['QD1'].update(title=f'{label}에 직접 연결된 옷과 특징을 설명하거나 평가한 구절이 있는가?',
                         purpose='대상이 명확한 저장 구절과 관계 근거를 확인한다.')
    passages=[]
    for r in db.execute(evidence_sql,(center,first)):
        q=quote(r)
        passages.append(dict(id=r['id'],document_id=r['native_id'],quote=q['before']+q['hit']+q['after'],
                             day=r['day'],source=q['source'],period='current'))
    index=dict(feature_search=dict(label=label,questions=qs,evidence=passages))
    answers=[]
    for question in qs:
        meta,selected=search(index,question)
        answers.append(dict(question=meta['title'],found=meta['documents'],evidence=selected))
    result=dict(id=run_id,label=label,dataset=DATASETS[key],start=first,end=last,documents=chosen['now'],questions=answers)
    db.execute('INSERT OR IGNORE INTO monitor_verifications VALUES (?,?,?,?,?,?,?)',
               (run_id,version,key,first,last,center,json.dumps(result,ensure_ascii=False)))
    return result

def request_data(params,verify=False):
    with closing(sqlite3.connect(DATABASE,timeout=25)) as db, db:
        db.row_factory=sqlite3.Row
        db.execute('BEGIN IMMEDIATE' if verify else 'BEGIN')
        return issues(db,params,verify)

class MonitorHandler:
    def json_response(self,status,payload):
        data=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed=urlsplit(self.path)
        if parsed.path not in ('/api/monitor/issues','/api/monitor/analysis','/api/monitor/analyses','/api/monitor/products','/api/monitor/settings','/api/monitor/product-issues','/api/monitor/catalog'):
            return super().do_GET()
        params={k:v[-1] for k,v in parse_qs(parsed.query).items()}
        try:
            if parsed.path=='/api/monitor/catalog':
                from monitor_catalog import view
                result=view(params)
            elif parsed.path=='/api/monitor/product-issues':
                from monitor_product_issues import product_issues
                result=product_issues(params)
            elif parsed.path=='/api/monitor/settings':
                from monitor_workspace import settings
                result=settings()
            elif parsed.path=='/api/monitor/issues':
                result=request_data(params)
            else:
                import monitor_analysis
                if parsed.path.endswith('/products'):
                    result=monitor_analysis.category_products(params.get('analysis',''),params.get('category',''),
                                                              params.get('offset',0),params.get('limit',20))
                elif parsed.path.endswith('/analyses'):
                    result=monitor_analysis.history()
                elif params.get('configuration')=='1':
                    result=monitor_analysis.configuration()
                else:
                    result=monitor_analysis.fetch(params.get('id',''))
            self.json_response(200,result)
        except (ValueError,TypeError) as exc: self.json_response(400,{'error':str(exc)})
        except (OSError,sqlite3.Error) as exc: self.json_response(503,{'error':'로컬 색인을 읽을 수 없습니다. '+str(exc)})

    def do_POST(self):
        if self.path == '/api/monitor/catalog/register':
            return self.register_catalog()
        if self.path not in ('/api/monitor/verify','/api/monitor/analysis','/api/monitor/analysis/cancel','/api/monitor/analysis/resume'): return self.send_error(404)
        expected='http://127.0.0.1:'+str(self.server.server_port)
        if self.headers.get('Origin',expected)!=expected or self.headers.get_content_type()!='application/json':
            return self.send_error(403)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=4096: raise ValueError('요청 크기가 올바르지 않습니다.')
            params=json.loads(self.rfile.read(size))
            if not isinstance(params,dict) or any(not isinstance(v,str) for v in params.values()):
                raise ValueError('조회 조건을 확인하세요.')
            if self.path in ('/api/monitor/analysis/cancel','/api/monitor/analysis/resume'):
                import monitor_analysis
                if self.path.endswith('/cancel'):
                    result=monitor_analysis.cancel(params.get('id',''))
                else:
                    if params.get('retryFailed')!='true': raise ValueError('실패한 호출의 재개를 명시하세요.')
                    result=monitor_analysis.resume(params.get('id',''))
            elif self.path.endswith('/analysis'):
                import monitor_analysis
                result=monitor_analysis.start(params)
            else:
                result=request_data(params,True)
            self.json_response(200,result)
        except (ValueError,TypeError) as exc: self.json_response(400,{'error':str(exc)})
        except (OSError,sqlite3.Error) as exc: self.json_response(503,{'error':str(exc)})

    def register_catalog(self):
        from monitor_catalog import register, RegistrationError
        expected='http://127.0.0.1:'+str(self.server.server_port)
        if self.headers.get('Origin',expected)!=expected or self.headers.get_content_type()!='application/json':
            return self.send_error(403)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=16384: raise ValueError('요청 크기가 올바르지 않습니다.')
            params=json.loads(self.rfile.read(size))
            if not isinstance(params,dict): raise ValueError('등록 내용을 확인하세요.')
            self.json_response(200,register(params))
        except RegistrationError as exc: self.json_response(exc.status,{'error':str(exc)})
        except (ValueError,TypeError,AttributeError) as exc: self.json_response(400,{'error':str(exc)})
        except (OSError,sqlite3.Error) as exc: self.json_response(503,{'error':str(exc)})
