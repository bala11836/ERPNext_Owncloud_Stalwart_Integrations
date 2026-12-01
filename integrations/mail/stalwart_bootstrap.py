#!/usr/bin/env python3
"""Native Stalwart v1.1 JMAP configuration from a private operator profile.

Keep the recovery credential and this profile on the deployment host. Test mode
retargets OIDC, removes copied local account credentials and disables protocol
listeners; the workspace egress policy separately blocks external delivery. On both
tiers people may use mail only through our own clients (P18, `restrict_people`).
"""
import argparse
import base64
import gzip
import json
from pathlib import Path
import urllib.request
import subprocess
import time


class NativeError(RuntimeError):
    def __init__(self,method,result):
        super().__init__('Native Mail operation failed: '+method)
        self.kind=result.get('type')
        self.bootstrap='bootstrap mode' in result.get('description','').lower()
        self.invalid_fields=[field for section in ['notCreated','notUpdated']
            for problem in (result.get(section) or {}).values() for field in problem.get('properties',[])]
        # Error codes only (for example alreadyExists); never descriptions or payloads.
        self.item_types=sorted({problem.get('type') for section in ['notCreated','notUpdated','notDestroyed']
            for problem in (result.get(section) or {}).values()})


class Client:
    def __init__(self,url,credential):
        self.url=url.rstrip('/');self.authorization='Basic '+base64.b64encode(credential.encode()).decode()

    def call(self,method,arguments,using=('urn:ietf:params:jmap:core',)):
        body=json.dumps({'using':list(using),'methodCalls':[[method,arguments,'operation']]}).encode()
        request=urllib.request.Request(self.url+'/jmap',data=body,
            headers={'Authorization':self.authorization,'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=60) as response:data=response.read()
        if data[:2]==b'\x1f\x8b':data=gzip.decompress(data)
        name,result,_=json.loads(data)['methodResponses'][0]
        if name=='error' or result.get('notCreated') or result.get('notUpdated') or result.get('notDestroyed'):
            # Native errors may echo submitted fields. Never print the payload.
            raise NativeError(method,result)
        return result


# P18 (owner, 29 November 2026): people use mail only in the Desk's webmail and in our phone app, both signed in
# through the sign-in service with a passkey. Other mail apps are refused by the server itself:
# - no IMAP, POP3 or ManageSieve listener, and no SMTP listener except port 25 (mail from other servers) and
#   465 (our sender-only service accounts, MAIL-2; their source networks are limited by their app passwords);
# - the built-in User role, which people hold, is denied the IMAP, POP3 and ManageSieve permissions and may not make
#   app passwords, API keys, Stalwart passkeys or a password of its own. The denials are added to the role's
#   `disabledPermissions`, the same way mail retention (P69) denies permanent deletion, so the two keep each other;
# - people hold no password, app password or API key, so nothing but a sign-in token from our clients works.
# The service accounts have roles of their own (`Custom`) and are left alone, as are administrators.
DENIED_PREFIXES=('imap','pop3','sieve')
DENIED={'sysAppPasswordCreate','sysAppPasswordUpdate','sysApiKeyCreate','sysApiKeyUpdate',
        'sysPasskeyCreate','sysPasskeyUpdate','sysAccountPasswordUpdate'}
SMTP_PORTS={'25','465'}


def listener_ports(row):
    return {str(address).rsplit(':',1)[-1] for address in (row.get('bind') or {})}


def unwanted_listener(row,tier):
    protocol=str(row.get('protocol','')).lower()
    if protocol in {'imap','pop3','managesieve'}:return True
    # Test keeps no SMTP at all: the workspace egress policy and the absent port bindings stop delivery there.
    return protocol=='smtp' and (tier=='test' or not listener_ports(row)<=SMTP_PORTS)


def denied_permissions(user_role):
    """The User role's denials after P18: what it has, plus every other-app and own-credential permission."""
    names=set(user_role.get('enabledPermissions') or {})|DENIED
    return {**(user_role.get('disabledPermissions') or {}),
            **{name:True for name in names if name.startswith(DENIED_PREFIXES) or name in DENIED}}


def restrict_people(client,tier):
    listeners=client.call('x:NetworkListener/get',{})['list']
    destroy=[row['id'] for row in listeners if unwanted_listener(row,tier)]
    if destroy:client.call('x:NetworkListener/set',{'destroy':destroy})
    users=[row for row in client.call('x:Role/get',{})['list']
           if row.get('description')=='User' and not row.get('memberTenantId')]
    if len(users)!=1:raise ValueError('The built-in User role could not be identified')
    user_role=users[0]
    denied=denied_permissions(user_role)
    changed=bool(destroy)
    if denied!=(user_role.get('disabledPermissions') or {}):
        client.call('x:Role/set',{'update':{user_role['id']:{'disabledPermissions':denied}}});changed=True
    people=[row for row in client.call('x:Account/get',{})['list']
            if row.get('@type')=='User' and (row.get('roles') or {}).get('@type')=='User']
    removed=0
    for person in people:
        for kind in ['x:AppPassword','x:ApiKey']:
            found=client.call(kind+'/get',{'accountId':person['id']}).get('list',[])
            if found:
                client.call(kind+'/set',{'accountId':person['id'],'destroy':[row['id'] for row in found]});removed+=len(found)
    with_credentials={row['id']:{'credentials':{}} for row in people if row.get('credentials')}
    if with_credentials:client.call('x:Account/set',{'update':with_credentials})
    # Listeners and role permissions are read by the running server at start only (seen on the test server: a closed
    # listener still answered and a person could still make an app password until a restart).
    return {'listeners_closed':len(destroy),'people':len(people),'credentials_removed':removed+len(with_credentials),
            'restart_needed':changed}


# P149 (owner, 1 December 2026): the mail server tells the ERP about new mail and changed mail, and the ERP sends
# content-free alerts to the phones (erpnext_drive_integrations/notifications/mail.py). Only these two events, signed
# with a shared key; the ERP reads nothing else from them.
ALERT_EVENTS={'message-ingest.ham':True,'jmap.method-call':True}


def alert_webhook(client,alerts):
    """Create or update the one webhook to the ERP (found by its address). Returns True when it changed. The key is
    read from a file on the deployment host and sent to the mail server only; it is never printed."""
    url=alerts['url']
    if not url.startswith(('https://','http://')) or '/api/method/' not in url:
        raise ValueError('The alert webhook must point at the ERP method')
    key=Path(alerts['signature_key_file']).read_text().strip()
    if len(key)<32:raise ValueError('The alert webhook key must be at least 32 characters')
    headers={'X-Frappe-Site-Name':alerts['site']} if alerts.get('site') else {}
    wanted={'enable':True,'url':url,'level':'trace','events':ALERT_EVENTS,'eventsPolicy':'include',
        'lossy':False,'throttle':1000,'timeout':10000,'httpHeaders':headers,
        'signatureKey':{'@type':'Value','secret':key}}
    current=[row for row in client.call('x:WebHook/get',{})['list'] if row.get('url')==url]
    if not current:
        client.call('x:WebHook/set',{'create':{'alerts':wanted}});return True
    row=current[0]
    same=all(row.get(k)==v for k,v in wanted.items() if k!='signatureKey')
    # The stored key is not read back (the server may not return it); it is written again every run.
    client.call('x:WebHook/set',{'update':{row['id']:wanted}})
    return not same


def configure(profile):
    if profile['tier'] not in {'test','production'}:raise ValueError('Unknown deployment tier')
    client=Client(profile['admin_url'],profile['recovery_credential'])
    directory={'@type':'Oidc','description':profile.get('directory_name','Workspace SSO'),
        'issuerUrl':profile['issuer'],'claimUsername':profile.get('claim_username','office_mailbox'),
        'claimGroups':None,'claimName':None,
        # P18: only our own clients' sign-ins are accepted: the webmail's, and the phone app's once it has one.
        'acceptedAudiences':{name:True for name in [profile['client_id'],*profile.get('extra_client_ids',[])]},
        'opaqueTokenValidation':'none','unscopedTokens':'interoperable',
        'skipAudienceValidation':False,'allowIdTokenClaims':False,'allowInvalidCerts':False,
        'trustedProvider':False,'lenientIssuerMatch':False,'usernameDomain':None}
    try:current=client.call('x:Directory/get',{})['list']
    except NativeError as error:
        if error.kind!='forbidden' or not error.bootstrap:raise
        from urllib.parse import urlsplit
        def activate():
            subprocess.run(['docker','restart',profile['container']],check=True,stdout=subprocess.DEVNULL)
            for attempt in range(30):
                try:return client.call('x:Directory/get',{})['list']
                except NativeError as state:
                    if state.kind=='forbidden' and state.bootstrap:return None
                    raise
                except OSError:
                    if attempt==29:raise
                    time.sleep(1)
        # Recover an interrupted previous setup before trying to create its
        # default domain again. Only a server still in bootstrap restarts here.
        current=activate()
        if current is None:
            client.call('x:Bootstrap/set',{'update':{'singleton':{
                'defaultDomain':profile['mail_domain'],
                'defaultHostname':profile.get('mail_hostname') or urlsplit(profile['public_url']).hostname,
                'requestTlsCertificate':False,'generateDkimKeys':profile['tier']=='production'}}})
            current=activate()
            if current is None:raise RuntimeError('Native Mail bootstrap did not activate')
    match=next((row for row in current if row.get('description')==directory['description']),None)
    if not match and profile['tier']=='test':
        oidc=[row for row in current if row.get('@type')=='Oidc']
        if len(oidc)==1:match=oidc[0]
    if match:
        ident=match['id'];client.call('x:Directory/set',{'update':{ident:directory}})
    else:ident=client.call('x:Directory/set',{'create':{'workspace':directory}})['created']['workspace']['id']
    domain_rows=client.call('x:Domain/get',{})['list']
    domain=next((row for row in domain_rows if row['name']==profile['mail_domain']),None)
    if not domain:
        domain_id=client.call('x:Domain/set',{'create':{'workspace':{'name':profile['mail_domain'],'enable':True}}})['created']['workspace']['id']
    else:domain_id=domain['id']
    accounts=client.call('x:Account/get',{})['list']
    by_name={row['name']:row for row in accounts if row.get('domainId')==domain_id}
    for account in profile.get('accounts',[]):
        if account['name'] in by_name:continue
        value={'@type':account['type'],'name':account['name'],'domainId':domain_id,
               'description':account.get('description',account['name']),
               'roles':{'@type':'User' if account['type']=='User' else 'Default'}}
        created=client.call('x:Account/set',{'create':{'account':value}})['created']['account']
        by_name[account['name']]=dict(value,id=created['id'])
    for account in profile.get('accounts',[]):
        if account['type']!='User' or 'groups' not in account:continue
        membership={by_name[group]['id']:True for group in account['groups']}
        client.call('x:Account/set',{'update':{by_name[account['name']]['id']:{'memberGroupIds':membership}}})
    client.call('x:Authentication/set',{'update':{'singleton':{'directoryId':ident}}})
    policy=restrict_people(client,profile['tier'])
    if profile.get('alerts'):
        # Telemetry sinks are built when the server loads its settings. A webhook made through the API had delivered
        # nothing after 20 seconds on the test server without a restart (1 December 2026; the cause, a reload or the
        # network, is not yet known), so a change restarts the server, as for listeners.
        policy['alert_webhook_changed']=alert_webhook(client,profile['alerts'])
        policy['restart_needed']=policy['restart_needed'] or policy['alert_webhook_changed']
    if policy['restart_needed'] and profile['tier']=='production':
        subprocess.run(['docker','restart',profile['container']],check=True,stdout=subprocess.DEVNULL)
        for attempt in range(30):
            try:client.call('x:Directory/get',{});break
            except OSError:
                if attempt==29:raise
                time.sleep(1)
    if profile['tier']=='test':
        from urllib.parse import urlsplit
        hostname = urlsplit(profile['public_url']).hostname
        settings = client.call('x:SystemSettings/get', {'ids':['singleton']})['list'][0]
        services = {key:dict(value, hostname=hostname, cleartext=False)
                    for key,value in settings['services'].items()}
        client.call('x:SystemSettings/set', {'update':{'singleton':{
            'defaultHostname':hostname, 'services':services}}})
        accounts=client.call('x:Account/get',{})['list']
        updates={row['id']:{'credentials':{}} for row in accounts if row.get('@type')=='User'}
        if updates:client.call('x:Account/set',{'update':updates})
        listeners=client.call('x:NetworkListener/get',{})['list']
        destroy=[row['id'] for row in listeners if unwanted_listener(row,'test')]
        if destroy:client.call('x:NetworkListener/set',{'destroy':destroy})
        # Native settings persist immediately but session advertisements are
        # cached by the running server. Activate them before opening webmail.
        subprocess.run(['docker','restart',profile['container']],check=True,stdout=subprocess.DEVNULL)
        request=urllib.request.Request(client.url+'/.well-known/jmap',
            headers={'Authorization':client.authorization})
        for attempt in range(30):
            try:
                with urllib.request.urlopen(request,timeout=30) as response:session=json.load(response)
                break
            except OSError:
                if attempt==29:raise
                time.sleep(1)
        for key in ['apiUrl','downloadUrl','uploadUrl','eventSourceUrl']:
            if urlsplit(session[key]).hostname != hostname:
                raise RuntimeError('Test Mail still advertises a non-test endpoint')
    return {'configured':True,'tier':profile['tier'],'account_names':sorted(by_name),'people_policy':policy}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--profile',required=True)
    print(configure(json.loads(Path(parser.parse_args().profile).read_text())))
