# T9 demo only: a made-up Entra directory for the test admin. Never deployed.
import os
import uuid

from os2datascanner.projects.admin.import_services.msgraph_directory import GroupInfo

def gid(name):
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, "t9-demo-group-" + name))


ECON, ECON_LEAD, ECON_DPO = gid("okonomi"), gid("okonomi-ledere"), gid("dpo-okonomi")
IT_OPS, IT_DEV, HR = gid("it-drift"), gid("it-udvikling"), gid("hr")
UNIV_DPO, OLD = gid("universelle-dpo"), gid("gammel-afdeling")


def person(key, first, last, enabled=True):
    return {"id": str(uuid.uuid5(uuid.NAMESPACE_DNS, "t9-demo-user-" + key)),
            "givenName": first, "surname": last, "mail": f"{key}@demo-kommune.example",
            "userPrincipalName": f"{key}@demo-kommune.example", "userType": "Member",
            "accountEnabled": enabled}


P = {k: person(k, *v) for k, v in {
    "anna": ("Anna", "Jensen"), "bent": ("Bent", "Nielsen"), "camilla": ("Camilla", "Hansen"),
    "dorte": ("Dorte", "Pedersen"), "erik": ("Erik", "Andersen"),
    "frida": ("Frida", "Christensen"), "gustav": ("Gustav", "Larsen"),
    "helle": ("Helle", "Sørensen"), "ib": ("Ib", "Rasmussen"), "jonas": ("Jonas", "Jørgensen"),
    "karen": ("Karen", "Petersen"), "lars": ("Lars", "Madsen"), "mette": ("Mette", "Kristensen"),
    "niels": ("Niels", "Olsen"), "ole": ("Ole", "Thomsen"), "pia": ("Pia", "Poulsen"),
    "rasmus": ("Rasmus", "Johansen"), "sofie": ("Sofie", "Møller"),
}.items()}
P["tove"] = person("tove", "Tove", "Knudsen", enabled=False)
P["hr1"] = person("hr1", "Hanne", "Berg")
ECON_STAFF = ["anna", "bent", "camilla", "dorte", "erik", "frida", "gustav", "helle", "ib",
              "jonas", "karen", "lars"]
EXTRA = [("Agnete", "Holm"), ("Bjarne", "Lund"), ("Charlotte", "Dahl"), ("Dennis", "Bach"),
         ("Eva", "Krogh"), ("Finn", "Vestergaard"), ("Grethe", "Mortensen"), ("Henrik", "Friis"),
         ("Inge", "Bang"), ("Jens", "Kjær"), ("Kirsten", "Laursen"), ("Leif", "Svendsen"),
         ("Maja", "Eriksen"), ("Nikolaj", "Berg"), ("Oda", "Nygaard")]
for i, (first, last) in enumerate(EXTRA):
    P[f"ok{i}"] = person(f"ok{i}", first, last)
ECON_STAFF += [f"ok{i}" for i in range(len(EXTRA))]


def directory_for(stage):
    groups = [
        GroupInfo(ECON, "Økonomi", False, True, False, False),
        GroupInfo(ECON_LEAD, "Økonomi - ledere", False, True, False, False),
        # Stage 2: someone made the DPO group a public Microsoft 365 group
        GroupInfo(ECON_DPO, "DPO - Økonomi", stage >= 2, stage < 2, False, stage >= 2),
        GroupInfo(IT_OPS, "IT-Drift", True, False, False, False),
        GroupInfo(IT_DEV, "IT-Udvikling", True, False, False, False),
        GroupInfo(HR, "HR", False, True, False, False),
        GroupInfo(UNIV_DPO, "Universelle DPO'er", False, True, False, False),
    ]
    econ = ECON_STAFF if stage < 3 else ECON_STAFF[:1]   # stage 3: Økonomi emptied by mistake
    if stage == 4:   # stage 4: DEMO_LEAVERS people leave Økonomi
        econ = ECON_STAFF[:len(ECON_STAFF) - int(os.environ["DEMO_LEAVERS"])]
    members = {
        ECON: [P[k] for k in econ],
        ECON_LEAD: [P["anna"] if stage == 1 else P["bent"]],
        ECON_DPO: [P["camilla"]],
        IT_OPS: [P[k] for k in ("mette", "niels", "ole", "tove")
                 if not (stage >= 2 and k == "ole")],
        IT_DEV: [P[k] for k in ("pia", "rasmus")],
        HR: [P["hr1"]],
        UNIV_DPO: [P["sofie"]],
    }
    owners = {IT_OPS: [P["mette"]], IT_DEV: [P["pia"], P["sofie"]]}

    class Fake:
        gc = None

        def all_groups(self):
            return groups

        def group(self, group_id):
            return next((g for g in groups if g.id == str(group_id)), None)

        def search_groups(self, prefix, limit=25, group_type="any"):
            return [g for g in self.groups_starting_with(prefix) if g.has_type(group_type)][:limit]

        def groups_starting_with(self, prefix):
            return [g for g in groups if g.name.casefold().startswith(prefix.casefold())]

        def transitive_members(self, group_id):
            return members.get(str(group_id), [])

        def owners(self, group_id):
            return owners.get(str(group_id), [])

        def managers(self, ids):
            boss = {**{P[k]["id"]: P["anna"] for k in ECON_STAFF[1:]},
                    **{P[k]["id"]: P["mette"] for k in ("niels", "ole", "tove")}}
            return {uid: boss.get(uid) for uid in ids}
    Fake.members = Fake.transitive_members
    return Fake()


