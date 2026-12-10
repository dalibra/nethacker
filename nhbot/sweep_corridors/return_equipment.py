"""Keep protective armor equipped and reserve unknown unicorn horns for a life-threatening illness."""
from nle import nethack as nh
from .endgame import inventory, text


class ReturnEquipment:
    def __init__(self,mode):
        self.mode=mode
        self.wear=None
        self.pause={}

    def prepare(self,obs):
        b=obs["blstats"]
        if self.mode in ("cure","cure-armor") and int(b[25]) & (nh.BL_MASK_FOODPOIS | nh.BL_MASK_TERMILL):
            return obs
        rows=None
        for i,(l,r) in enumerate(zip(obs["inv_letters"],obs["inv_strs"])):
            if not l:
                continue
            words=bytes(r).split(b"\0",1)[0].lower()
            if b"unicorn horn" not in words or any(w in words.split() for w in (b"blessed", b"uncursed")):
                continue
            if rows is None:
                rows=obs["inv_strs"].copy()
            # This filtering applies only to optional cure selection. Preserve the raw native inventory.
            name=b"an unidentified tool"
            rows[i].fill(0)
            rows[i,:len(name)]=list(name)
        return obs if rows is None else dict(obs,inv_strs=rows)

    def key(self,obs):
        msg=text(obs["message"]).lower()
        if "shall i remove" in msg or "may i remove" in msg:
            return ord("n")
        if self.wear:
            if obs["misc"][2]:
                return 32
            letter=self.wear
            self.wear=None
            if "what do you want to wear" in msg:
                return letter
        if "armor" not in self.mode or any(obs["misc"]):
            return None
        now=int(obs["blstats"][20])
        gear=inventory(obs)
        for names in (("dragon scale mail",),("of reflection","shield"),("speed boots",),("gloves",),("skull cap","helm")):
            for l,s in gear:
                if "shield" in names and "shield" not in s:
                    continue
                if "being worn" in s or not any(w in s for w in names) or now<self.pause.get(l,-1):
                    continue
                if "boots" in s and any(("boots" in r or "shoes" in r) and "being worn" in r for _,r in gear):
                    continue
                self.wear=l
                self.pause[l]=now+15
                return int(nh.Command.WEAR)
        return None
