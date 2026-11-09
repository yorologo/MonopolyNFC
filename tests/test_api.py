"""HTTP end-to-end con sesión, CSRF, PIN, idempotencia y recursos offline."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from monopoly_nfc import create_app
from monopoly_nfc.db import init_database,check_database


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="monopoly-http-test-")
        self.addCleanup(self.temp.cleanup)
        self.instance=Path(self.temp.name)/"instance"
        init_database(self.instance)
        self.app=create_app({"TESTING":True,"INSTANCE_PATH":self.instance})
        self.client=self.app.test_client()
        self.seq=0
        data=self.client.get("/api/v1/session").json
        self.csrf=data["csrf_token"]
        self.assertFalse(data["admin_configured"])

    def post(self,path,data=None,*,key=None,origin="http://localhost",csrf=None):
        self.seq+=1
        return self.client.post(path,json={} if data is None else data,
            headers={"Origin":origin,
                     "X-CSRF-Token":csrf if csrf is not None else self.csrf,
                     "Idempotency-Key":key or "http-key-%012d"%self.seq})

    def create(self):
        r=self.post("/api/v1/games",{"profile_id":"DEMO_US_CLASSIC"})
        self.assertEqual(r.status_code,201,r.json)
        return r.json["game"]

    def action(self,g,action,data=None,key=None):
        r=self.post("/api/v1/games/"+g["id"]+"/actions",
                    {"action":action,"data":data or {},
                     "expected_version":g["state_version"]},key=key)
        self.assertEqual(r.status_code,200,r.json)
        return r.json["game"]

    def test_home_and_assets_only_local(self):
        for path in ("/","/static/app.css","/static/app.mjs",
                     "/diagnostics/nfc","/nfc.mjs","/app.mjs","/styles.css"):
            r=self.client.get(path)
            self.assertEqual(r.status_code,200,path)
            self.assertEqual(r.headers["Cache-Control"],"no-store")
            self.assertIn("default-src 'none'",r.headers["Content-Security-Policy"])
            self.assertNotIn("Access-Control-Allow-Origin",r.headers)
            r.close()
        home=self.client.get("/").data.decode()
        self.assertIn("Banca virtual de mesa",home)
        self.assertNotIn("cdn.tailwindcss.com",home)

    def test_economic_recovery_requires_banker_and_survives_new_app(self):
        g=self.create()
        for name,icon in (('Uno','🚗'),('Dos','🎩')):
            g=self.action(g,'JOIN',{'name':name,'icon':icon})
        for action,data in (('START',{}),('ROLL',{'die_a':1,'die_b':2}),('CONFIRM_MOVE',{}),('BUY',{})):
            g=self.action(g,action,data)
        args={'action':'REVERSE_OPERATION','data':{'recovery_id':g['recovery']['id'],'confirmation':'CORREGIR'},
              'expected_version':g['state_version']}
        path='/api/v1/games/'+g['id']+'/actions'
        blocked=self.post(path,args)
        self.assertEqual(blocked.status_code,403)
        self.assertEqual(blocked.json['code'],'ADMIN_AUTH_REQUIRED')
        self.assertEqual(self.client.get('/api/v1/games/current').json['game']['players'][0]['balance'],1440)
        self.app=create_app({'TESTING':True,'INSTANCE_PATH':self.instance})
        self.client=self.app.test_client()
        self.csrf=self.client.get('/api/v1/session').json['csrf_token']
        self.assertEqual(self.post('/api/v1/admin/setup',{'pin':'345678'}).status_code,200)
        recovered=self.post(path,args)
        self.assertEqual(recovered.status_code,200,recovered.json)
        self.assertEqual(recovered.json['game']['players'][0]['balance'],1500)

    def test_csrf_origin_rejected_before_game_mutation(self):
        path="/api/v1/games"
        payload={"profile_id":"DEMO_US_CLASSIC"}
        self.assertEqual(self.client.post(path,json=payload).status_code,403)
        self.assertEqual(self.post(path,payload,origin="http://evil.invalid").status_code,403)
        self.assertEqual(self.post(path,payload,csrf="wrong").status_code,403)
        self.assertIsNone(self.client.get("/api/v1/games/current").json["game"])

    def test_bad_hosts_and_content_type(self):
        self.assertEqual(self.client.get("/",headers={"Host":"attacker.invalid"}).status_code,400)
        r=self.client.post("/api/v1/games",data="not JSON",
          headers={"Origin":"http://localhost","X-CSRF-Token":self.csrf})
        self.assertEqual(r.status_code,415)

    def test_cannot_create_two_open_games(self):
        first=self.create()
        with self.assertRaises(AssertionError):
            self.create()
        # Reintento con la misma clave y datos: misma partida.
        self.assertEqual(self.client.get("/api/v1/games/current").json["game"]["id"],first["id"])

    def test_nfc_cards_are_game_equipment_not_persistent_people(self):
        self.assertEqual(self.client.get("/api/v1/nfc/player-cards").json["cards"],[])
        impossible=self.post("/api/v1/games",{
            "profile_id":"DEMO_US_CLASSIC","require_player_cards":True})
        self.assertEqual(impossible.status_code,422)
        self.assertEqual(impossible.json["code"],"PLAYER_CARDS_REQUIRED")
        tags=[]
        for _ in range(2):
            prepared=self.post("/api/v1/nfc/prepare",{"kind":"PLAYER"})
            self.assertEqual(prepared.status_code,200,prepared.json)
            token=prepared.json["payload"]
            tag_id=prepared.json["tag_id"]
            verify=self.post("/api/v1/nfc/verify",{"tag_id":tag_id,"payload":token})
            self.assertEqual(verify.status_code,200,verify.json)
            tags.append((tag_id,token))
        listing=self.client.get("/api/v1/nfc/player-cards")
        self.assertEqual(listing.status_code,200)
        self.assertEqual(len(listing.json["cards"]),2)
        self.assertNotIn(tags[0][1],str(listing.json))
        game=self.post("/api/v1/games",{
            "profile_id":"DEMO_US_CLASSIC","require_player_cards":True})
        self.assertEqual(game.status_code,201,game.json)
        g=game.json["game"]
        self.assertTrue(g["require_player_cards"])
        base="/api/v1/games/"+g["id"]+"/actions"
        absent=self.post(base,{
            "action":"JOIN","data":{"name":"Persona A","icon":"🚗"},
            "expected_version":g["state_version"]})
        self.assertEqual(absent.status_code,422)
        self.assertEqual(absent.json["code"],"PLAYER_CARD_REQUIRED")
        g=self.action(g,"JOIN",{"name":"Persona A","icon":"🚗","nfc_token":tags[0][1]})
        self.assertEqual(g["players"][0]["card_id"],tags[0][0])
        self.assertNotIn(tags[0][1],str(g))
        claimed=self.client.get("/api/v1/nfc/player-cards").json["cards"]
        self.assertFalse(next(c for c in claimed if c["card_id"]==tags[0][0])["available"])
        duplicate=self.post(base,{
            "action":"JOIN","data":{"name":"Persona B","icon":"🎩",
                                     "nfc_token":tags[0][1]},
            "expected_version":g["state_version"]})
        self.assertEqual(duplicate.status_code,409)
        self.assertEqual(duplicate.json["code"],"PLAYER_CARD_IN_USE")
        g=self.action(g,"JOIN",{"name":"Persona B","icon":"🎩","nfc_token":tags[1][1]})
        g=self.action(g,"START")
        self.assertEqual(g["status"],"ACTIVE")

    def test_registration_turn_full_round_trip(self):
        g=self.create()
        self.assertEqual(g["status"],"REGISTERING")
        g=self.action(g,"JOIN",{"name":"Uno","icon":"🚗"})
        g=self.action(g,"JOIN",{"name":"Dos","icon":"🐈"})
        g=self.action(g,"START")
        self.assertEqual(g["status"],"ACTIVE")
        g=self.action(g,"ROLL",{"die_a":1,"die_b":2})
        self.assertEqual(g["pending"]["kind"],"MOVE_CONFIRM")
        g=self.action(g,"CONFIRM_MOVE")
        self.assertEqual(g["pending"]["kind"],"PURCHASE_DECISION")
        g=self.action(g,"BUY")
        self.assertEqual(g["players"][0]["balance"],1440)
        self.assertTrue(g["physical_actions"])
        g=self.action(g,"CONFIRM_PHYSICAL",{"physical_id":g["physical_actions"][0]["id"]})
        g=self.action(g,"END_TURN")
        self.assertEqual(g["turn_order"],1)
        self.assertEqual(self.client.get("/api/v1/games/current").json["game"]["state_version"],
                         g["state_version"])

    def test_retry_does_not_award_extra_funds(self):
        g=self.create()
        data={"action":"JOIN","data":{"name":"Gato","icon":"🐈"},
              "expected_version":g["state_version"]}
        key="repeat-test-0012345"
        a=self.post("/api/v1/games/"+g["id"]+"/actions",data,key=key)
        b=self.post("/api/v1/games/"+g["id"]+"/actions",data,key=key)
        self.assertEqual(a.json,b.json)
        self.assertEqual(len(b.json["game"]["players"]),1)
        self.assertEqual(b.json["game"]["players"][0]["balance"],1500)

    def test_admin_pin_and_verified_backup(self):
        g=self.create()
        r=self.post("/api/v1/admin/backup",{})
        self.assertEqual(r.status_code,403)
        self.assertEqual(self.post("/api/v1/admin/setup",{"pin":"123"}).status_code,403)
        r=self.post("/api/v1/admin/setup",{"pin":"345678"})
        self.assertEqual(r.status_code,200,r.json)
        backup=self.post("/api/v1/admin/backup",{})
        self.assertEqual(backup.status_code,200,backup.json)
        self.assertTrue((self.instance/backup.json["backup_file"]).exists())
        self.assertEqual(len(backup.json["sha256"]),64)

    def test_admin_required_to_abandon_active_game(self):
        g=self.create()
        g=self.action(g,"JOIN",{"name":"Uno","icon":"🚗"})
        g=self.action(g,"JOIN",{"name":"Dos","icon":"🐈"})
        g=self.action(g,"START")
        result=self.post("/api/v1/games/"+g["id"]+"/actions",{
            "action":"ABANDON","data":{"confirmation":"ABANDONAR"},
            "expected_version":g["state_version"]})
        self.assertEqual(result.status_code,403)
        self.assertEqual(self.post("/api/v1/admin/setup",{"pin":"345678"}).status_code,200)
        g=self.action(g,"ABANDON",{"confirmation":"ABANDONAR"})
        self.assertEqual(g["status"],"ABANDONED")

    def test_property_catalog_and_registration_during_setup(self):
        path="/api/v1/nfc/properties/DEMO_US_CLASSIC"
        first=self.client.get(path)
        self.assertEqual(first.status_code,200)
        titles=first.json["properties"]
        self.assertEqual(len(titles),28)
        self.assertEqual(titles[0]["name"],"Mediterranean Avenue")
        self.assertEqual(titles[0]["group"],"BROWN")
        self.assertEqual(titles[0]["status"],"UNREGISTERED")
        self.assertFalse(any("token" in p or "payload" in p for p in titles))
        self.assertEqual(self.client.get(
            "/api/v1/nfc/properties/INVALID_PROFILE").status_code,422)

        game=self.create()  # REGISTERING: todavía se pueden preparar etiquetas.
        prepared=self.post("/api/v1/nfc/prepare",{
            "kind":"PROPERTY","edition_id":"DEMO_US_CLASSIC","position":3})
        self.assertEqual(prepared.status_code,200,prepared.json)
        self.assertEqual(prepared.json["position"],3)
        self.assertEqual(prepared.json["status"],"RESERVED")
        self.assertEqual(next(p for p in self.client.get(path).json["properties"]
                              if p["position"]==3)["status"],"RESERVED")
        verified=self.post("/api/v1/nfc/verify",{
            "tag_id":prepared.json["tag_id"],"payload":prepared.json["payload"]})
        self.assertEqual(verified.status_code,200,verified.json)
        refreshed=next(p for p in self.client.get(path).json["properties"]
                       if p["position"]==3)
        self.assertEqual(refreshed["status"],"ACTIVE")
        self.assertEqual(refreshed["tag_id"],prepared.json["tag_id"])
        self.assertNotIn(prepared.json["payload"],str(self.client.get(path).json))
        duplicate=self.post("/api/v1/nfc/prepare",{
            "kind":"PROPERTY","edition_id":"DEMO_US_CLASSIC","position":3})
        self.assertEqual(duplicate.status_code,409,duplicate.json)

        game=self.action(game,"JOIN",{"name":"Uno","icon":"🚗"})
        game=self.action(game,"JOIN",{"name":"Dos","icon":"🎩"})
        game=self.action(game,"START")
        active=self.post("/api/v1/nfc/prepare",{"kind":"PLAYER"})
        self.assertEqual(active.status_code,409,active.json)
        self.assertEqual(active.json["code"],"GAME_LOCKED")
        self.assertEqual(len(self.client.get(path).json["properties"]),28)

    def test_nfc_resolve_never_mutates_game(self):
        reserve=self.post("/api/v1/nfc/prepare",{"kind":"PLAYER"})
        self.assertEqual(reserve.status_code,200,reserve.json)
        token=reserve.json["payload"]
        self.assertTrue(token.startswith("MNP:1:J:"))
        unverified=self.post("/api/v1/nfc/resolve",{"payload":token})
        self.assertEqual(unverified.status_code,409)
        active=self.post("/api/v1/nfc/verify",{
            "tag_id":reserve.json["tag_id"],"payload":token,
        })
        self.assertEqual(active.status_code,200)
        found=self.post("/api/v1/nfc/resolve",{"payload":token})
        self.assertEqual(found.json["kind"],"PLAYER")
        self.assertEqual(self.client.get("/api/v1/games/current").json["game"],None)

    def test_invalid_body_and_unknown_profile(self):
        r=self.post("/api/v1/games",{"profile_id":"../../secret"})
        self.assertEqual(r.status_code,422)
        self.assertEqual(self.client.get("/api/v1/games/current").json["game"],None)
        self.assertEqual(self.client.get("/api/v1/games/notfound").status_code,404)

    def test_sqlite_integrity_after_http_actions(self):
        g=self.create()
        for name,icon in [("Uno","🚗"),("Dos","🐈")]:
            g=self.action(g,"JOIN",{"name":name,"icon":icon})
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")


if __name__=="__main__":
    unittest.main()
