"""Correcciones atómicas y auditables de operaciones, sobre SQLite temporal."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from monopoly_nfc.db import connect, init_database, check_database
from monopoly_nfc.engine import create_game, execute, get_game, GameError
from monopoly_nfc.nfc import prepare, verify


class EconomicRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='monopoly-recovery-')
        self.addCleanup(self.temp.cleanup)
        self.instance=Path(self.temp.name)/'instance'
        init_database(self.instance)
        self.serial=0
        self.game=None

    def key(self):
        self.serial+=1
        return f'recovery-test-{self.serial:012d}'

    def act(self,action,**data):
        self.game=execute(self.game['id'],action,data,self.key(),self.game['state_version'],self.instance)
        return self.game

    def start(self,cards=False):
        self.cards=[]
        if cards:
            for _ in range(2):
                card=prepare('PLAYER',self.key(),instance=self.instance)
                verify(card['tag_id'],card['payload'],self.instance)
                self.cards.append(card)
            self.title=prepare('PROPERTY',self.key(),'DEMO_US_CLASSIC',3,self.instance)
            verify(self.title['tag_id'],self.title['payload'],self.instance)
        self.game=create_game('DEMO_US_CLASSIC',self.key(),self.instance,require_player_cards=cards)
        for i,icon in enumerate(('🚗','🎩')):
            self.act('JOIN',name=f'P{i}',icon=icon,**({'nfc_token':self.cards[i]['payload']} if cards else {}))
        self.act('START')

    def buy(self,cards=False):
        self.act('ROLL',die_a=1,die_b=2)
        self.act('CONFIRM_MOVE',**({'nfc_token':self.cards[0]['payload']} if cards else {}))
        self.act('BUY',**({'nfc_token':self.cards[0]['payload'],'nfc_property_token':self.title['payload']} if cards else {}))

    def reverse(self,**data):
        return self.act('REVERSE_OPERATION',recovery_id=self.game['recovery']['id'],confirmation='CORREGIR',**data)

    def physical(self):
        for item in list(self.game['physical_actions']):
            self.act('CONFIRM_PHYSICAL',physical_id=item['id'])

    def rejected(self,code,action,**data):
        before=get_game(self.game['id'],self.instance)
        with self.assertRaises(GameError) as caught:self.act(action,**data)
        self.assertEqual(caught.exception.code,code)
        self.assertEqual(get_game(self.game['id'],self.instance),before)

    def test_purchase_reversal_compensates_money_and_preserves_original_ledger(self):
        self.start();self.buy()
        self.assertTrue(self.game.get('recovery',{}).get('eligible'), 'La compra no ofrece recuperación segura')
        recovery_id=self.game['recovery']['id']
        conn=connect(self.instance,readonly=True)
        try:original=[tuple(r) for r in conn.execute('SELECT * FROM ledger_entries ORDER BY rowid')]
        finally:conn.close()
        self.reverse()
        self.assertEqual([p['balance'] for p in self.game['players']],[1500,1500])
        self.assertIsNone(next(p for p in self.game['properties'] if p['position']==3)['owner_id'])
        self.assertEqual(self.game['pending']['kind'],'PURCHASE_DECISION')
        self.assertEqual(self.game['recovery']['reason_code'],'ALREADY_REVERSED')
        conn=connect(self.instance,readonly=True)
        try:
            rows=[tuple(r) for r in conn.execute('SELECT * FROM ledger_entries ORDER BY rowid')]
            self.assertEqual(rows[:len(original)],original)
            self.assertEqual(len(rows),len(original)+2)
            self.assertEqual(conn.execute('SELECT SUM(delta) FROM ledger_entries').fetchone()[0],0)
        finally:conn.close()
        self.rejected('ALREADY_REVERSED','REVERSE_OPERATION',recovery_id=recovery_id,confirmation='CORREGIR')
        self.physical();self.act('BUY');self.physical()
        self.assertEqual(self.game['players'][0]['balance'],1440)
        self.assertEqual(check_database(self.instance)['sqlite_integrity'],'ok')

    def test_later_action_blocks_reversal_without_partial_mutation(self):
        self.start();self.buy();self.physical();self.act('END_TURN')
        self.assertFalse(self.game['recovery']['eligible'])
        self.rejected('RECOVERY_DEPENDENCIES','REVERSE_OPERATION',recovery_id=self.game['recovery']['id'],confirmation='CORREGIR')

    def test_mortgage_trade_reversal_restores_both_legs_and_owner(self):
        self.start();self.buy();self.physical()
        self.act('MORTGAGE',position=3)
        self.act('TRADE',position=3,buyer_id=self.game['players'][1]['id'],amount=40,
                 unmortgage_on_transfer=True,seller_accepted=True,buyer_accepted=True)
        self.physical();self.act('PAUSE');self.act('RESUME')
        self.game=get_game(self.game['id'],self.instance)
        self.reverse()
        self.assertEqual([p['balance'] for p in self.game['players']],[1470,1500])
        title=next(p for p in self.game['properties'] if p['position']==3)
        self.assertEqual(title['owner_id'],self.game['players'][0]['id'])
        self.assertTrue(title['mortgaged'])
        self.assertTrue(self.game['physical_actions'])

    def test_reversal_retry_uses_receipt_and_does_not_repeat_compensation(self):
        self.start();self.buy()
        args={'recovery_id':self.game['recovery']['id'],'confirmation':'CORREGIR'}
        key=self.key();version=self.game['state_version']
        once=execute(self.game['id'],'REVERSE_OPERATION',args,key,version,self.instance)
        twice=execute(self.game['id'],'REVERSE_OPERATION',args,key,version,self.instance)
        self.assertEqual(once,twice)
        self.assertEqual(get_game(self.game['id'],self.instance)['players'][0]['balance'],1500)

    def test_nfc_reversal_requires_affected_player_and_title(self):
        self.start(cards=True);self.buy(cards=True)
        rid=self.game['recovery']['id'];pid=self.game['players'][0]['id']
        self.rejected('NFC_CARD_REQUIRED','REVERSE_OPERATION',recovery_id=rid,confirmation='CORREGIR')
        self.rejected('NFC_PROPERTY_REQUIRED','REVERSE_OPERATION',recovery_id=rid,confirmation='CORREGIR',
                      player_nfc_tokens={pid:self.cards[0]['payload']})
        self.reverse(player_nfc_tokens={pid:self.cards[0]['payload']},
                     property_nfc_tokens={'3':self.title['payload']})
        self.assertEqual(self.game['players'][0]['balance'],1500)

    def test_no_recovery_for_legacy_operation_without_checkpoint(self):
        self.start();self.buy()
        conn=connect(self.instance)
        try:conn.execute("DELETE FROM audit_log WHERE kind='ECONOMIC_RECOVERY_POINT'")
        finally:conn.close()
        self.game=get_game(self.game['id'],self.instance)
        self.assertIsNone(self.game['recovery'])
        self.rejected('RECOVERY_UNAVAILABLE','REVERSE_OPERATION',recovery_id='unknown',confirmation='CORREGIR')

    def fixture(self,sql,args):
        conn=connect(self.instance)
        try:conn.execute(sql,args)
        finally:conn.close()
        self.game=get_game(self.game['id'],self.instance)

    def test_building_purchase_sale_and_liquidation_restore_stock_and_cash(self):
        self.start();self.buy();self.physical()
        self.fixture('UPDATE game_properties SET owner_id=? WHERE game_id=? AND position=1',
                     (self.game['players'][0]['id'],self.game['id']))
        self.act('BUY_BUILDING',position=1);self.reverse();self.physical()
        self.assertEqual(self.game['bank']['houses'],32)
        self.assertEqual(self.game['players'][0]['balance'],1440)
        self.act('BUY_BUILDING',position=1);self.physical()
        self.act('SELL_BUILDING',position=1);self.reverse();self.physical()
        self.assertEqual(self.game['bank']['houses'],31)
        self.assertEqual(self.game['players'][0]['balance'],1390)
        self.act('LIQUIDATE_GROUP',position=1);self.reverse();self.physical()
        self.assertEqual(self.game['bank']['houses'],31)
        self.assertEqual(self.game['players'][0]['balance'],1390)

    def test_rent_can_be_claimed_again_after_compensation(self):
        self.start()
        creditor=self.game['players'][1]['id']
        self.fixture('UPDATE game_properties SET owner_id=? WHERE game_id=? AND position=3',
                     (creditor,self.game['id']))
        self.act('ROLL',die_a=1,die_b=2);self.act('CONFIRM_MOVE')
        cid=self.game['claims'][0]['id']
        self.act('CLAIM_RENT',claim_id=cid,player_id=creditor)
        self.reverse()
        self.assertEqual([p['balance'] for p in self.game['players']],[1500,1500])
        self.assertEqual(self.game['claims'][0]['id'],cid)
        self.act('CLAIM_RENT',claim_id=cid,player_id=creditor)
        self.assertEqual([p['balance'] for p in self.game['players']],[1496,1504])
        self.reverse()
        self.act('CLAIM_RENT',claim_id=cid,player_id=creditor)
        self.assertEqual([p['balance'] for p in self.game['players']],[1496,1504])

    def test_debt_payment_can_be_repeated_after_compensation(self):
        self.start();self.buy();self.physical()
        debtor=self.game['players'][0]['id'];gid=self.game['id']
        self.fixture('UPDATE games SET pending_json=?,turn_state=\'BLOCKED\' WHERE id=?',
                     (json.dumps({'kind':'DEBT','debt_id':'recover-debt'}),gid))
        self.fixture("INSERT INTO debts(id,game_id,debtor_id,amount,cause,status,created_at) VALUES (?,?,?,200,'fixture','OPEN','2026-11-09')",
                     ('recover-debt',gid,debtor))
        self.act('PAY_DEBT',debt_id='recover-debt');self.reverse()
        self.assertEqual(self.game['players'][0]['balance'],1440)
        self.assertEqual(self.game['debts'][0]['id'],'recover-debt')
        self.act('PAY_DEBT',debt_id='recover-debt')
        self.assertEqual(self.game['players'][0]['balance'],1240)

    def test_auction_can_be_settled_again_after_compensation(self):
        self.start();self.act('ROLL',die_a=1,die_b=2);self.act('CONFIRM_MOVE')
        self.act('OPEN_AUCTION');self.act('BID',player_id=self.game['players'][1]['id'],amount=50)
        self.act('CLOSE_AUCTION');self.physical();self.reverse();self.physical()
        self.assertEqual(self.game['pending']['kind'],'AUCTION')
        self.assertEqual([p['balance'] for p in self.game['players']],[1500,1500])
        self.act('CLOSE_AUCTION')
        self.assertEqual(self.game['players'][1]['balance'],1450)

    def test_nfc_rent_correction_keeps_original_property_authorization(self):
        self.start(cards=True);self.buy(cards=True);self.physical();self.act('END_TURN')
        self.act('ROLL',die_a=1,die_b=2)
        self.act('CONFIRM_MOVE',nfc_token=self.cards[1]['payload'])
        self.act('CLAIM_RENT',claim_id=self.game['claims'][0]['id'],player_id=self.game['players'][0]['id'],
                 nfc_token=self.cards[0]['payload'],debtor_nfc_token=self.cards[1]['payload'],nfc_property_token=self.title['payload'])
        tokens={p['id']:self.cards[i]['payload'] for i,p in enumerate(self.game['players'])}
        self.rejected('NFC_PROPERTY_REQUIRED','REVERSE_OPERATION',recovery_id=self.game['recovery']['id'],
                      confirmation='CORREGIR',player_nfc_tokens=tokens)

    def test_state_divergence_and_missing_confirmation_are_fail_closed(self):
        self.start();self.buy()
        self.rejected('CONFIRMATION_REQUIRED','REVERSE_OPERATION',recovery_id=self.game['recovery']['id'])
        self.fixture('UPDATE accounts SET balance=balance+1 WHERE game_id=? AND player_id=?',
                     (self.game['id'],self.game['players'][0]['id']))
        self.rejected('RECOVERY_STATE_CHANGED','REVERSE_OPERATION',recovery_id=self.game['recovery']['id'],confirmation='CORREGIR')

    def test_hotel_sale_reversal_restores_houses_hotels_and_cash(self):
        self.start();self.buy();self.physical()
        owner=self.game['players'][0]['id'];gid=self.game['id']
        self.fixture('UPDATE game_properties SET owner_id=?,level=5 WHERE game_id=? AND position=1',(owner,gid))
        self.fixture('UPDATE game_properties SET level=4 WHERE game_id=? AND position=3',(gid,))
        self.fixture('UPDATE games SET houses_bank=28,hotels_bank=11 WHERE id=?',(gid,))
        self.act('SELL_BUILDING',position=1)
        self.assertEqual(self.game['bank'],{'houses':24,'hotels':12})
        self.reverse()
        self.assertEqual(self.game['bank'],{'houses':28,'hotels':11})
        self.assertEqual(self.game['players'][0]['balance'],1440)
        self.assertEqual(next(p for p in self.game['properties'] if p['position']==1)['level'],5)

    def test_using_jail_card_can_be_corrected_without_duplicating_card(self):
        self.start();self.act('ROLL',die_a=1,die_b=1);self.act('CONFIRM_MOVE')
        self.act('CHOOSE_CARD',card_id='CC-05');self.physical()
        # Fixture de decisión en cárcel, conservando el ejemplar retenido real.
        pid=self.game['players'][0]['id']
        self.fixture('UPDATE game_players SET position=10,in_jail=1 WHERE id=?',(pid,))
        self.fixture("UPDATE games SET turn_state='AWAITING_ROLL',extra_roll=0 WHERE id=?",(self.game['id'],))
        self.act('JAIL_CARD');self.reverse()
        self.assertTrue(self.game['players'][0]['in_jail'])
        self.assertEqual(self.game['players'][0]['held_jail_cards'],1)
        self.assertEqual(len(self.game['held_cards']),1)

    def test_third_jail_roll_fine_can_be_corrected_and_reapplied(self):
        self.start()
        pid=self.game['players'][0]['id']
        self.fixture('UPDATE game_players SET position=10,in_jail=1,jail_attempts=2 WHERE id=?',(pid,))
        self.act('JAIL_ROLL',die_a=1,die_b=2)
        self.reverse()
        self.assertEqual(self.game['players'][0]['balance'],1500)
        self.assertTrue(self.game['players'][0]['in_jail'])
        self.assertEqual(self.game['players'][0]['jail_attempts'],2)
        self.assertEqual(self.game['turn_state'],'AWAITING_ROLL')
        self.physical()
        self.act('JAIL_ROLL',die_a=1,die_b=2)
        self.assertEqual(self.game['players'][0]['balance'],1450)

    def test_nfc_trade_reversal_needs_both_participants(self):
        self.start(cards=True);self.buy(cards=True);self.physical()
        p0,p1=[p['id'] for p in self.game['players']]
        self.act('TRADE',position=3,buyer_id=p1,amount=100,seller_accepted=True,buyer_accepted=True,
                 nfc_token=self.cards[0]['payload'],buyer_nfc_token=self.cards[1]['payload'],
                 nfc_property_token=self.title['payload'])
        self.rejected('NFC_CARD_REQUIRED','REVERSE_OPERATION',recovery_id=self.game['recovery']['id'],
                      confirmation='CORREGIR',player_nfc_tokens={p0:self.cards[0]['payload']},
                      property_nfc_tokens={'3':self.title['payload']})
        self.reverse(player_nfc_tokens={p0:self.cards[0]['payload'],p1:self.cards[1]['payload']},
                     property_nfc_tokens={'3':self.title['payload']})
        self.assertEqual([p['balance'] for p in self.game['players']],[1440,1500])

    def test_failure_after_compensation_rolls_back_money_assets_and_audit(self):
        self.start();self.buy();self.physical()
        self.act('MORTGAGE',position=3)
        self.act('TRADE',position=3,buyer_id=self.game['players'][1]['id'],amount=40,
                 unmortgage_on_transfer=True,seller_accepted=True,buyer_accepted=True)
        self.fixture("CREATE TRIGGER reject_title_restore BEFORE UPDATE OF owner_id ON game_properties BEGIN SELECT RAISE(ABORT,'fixture restoration failure'); END",())
        self.rejected('DATA_CONFLICT','REVERSE_OPERATION',recovery_id=self.game['recovery']['id'],confirmation='CORREGIR')
        self.fixture('DROP TRIGGER reject_title_restore',())
        self.reverse()
        self.assertEqual([p['balance'] for p in self.game['players']],[1470,1500])


if __name__=='__main__':unittest.main()
