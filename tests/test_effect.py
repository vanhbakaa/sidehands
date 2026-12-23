"""After every step the agent hears whether it took effect, so it neither believes in a lost click nor repeats a good one."""
import re
import time

from common import at, call, ensure_hub, form, ok, ref


def test_a_whole_job_in_one_call():
    """Things can be named without a look before, and the answer tells what is different now, so no look is needed after."""
    ensure_hub()
    w, console = form("Ann", 180, "effect2")
    act = lambda *steps: call("Ann", "act", target=w, steps=list(steps), image=False)
    try:
        t = ok("Ann", "act", target=w, steps=[{"do": "set", "name": "Name", "text": "một lượt"}, {"do": "click", "name": "agree"},
                                              {"do": "click", "name": "Save"}, {"do": "wait", "text": "save=1", "seconds": 5}], image=False)["text"]
        first, *new = t.split("\n")
        assert first.startswith("set, and it shows that text; clicked, now on; clicked"), t
        assert new[0] == "New or different now:" and any('edit "Name" = "một lượt"' in x for x in new), t
        again = act({"do": "click", "name": "Agree"})["text"]
        assert again == "clicked, now off", "only what changed, not the whole window again"
        look = ok("Ann", "look", target=w, image=False)["text"]
        assert all(ref(look, n) == ref(t, n) for n in ("Agree", "Name", "row 1")), "a ref stays with its thing"
        start = time.time()
        e = act({"do": "click", "name": "Save"}, {"do": "click", "name": "No such thing"})["error"]
        assert "NOT_FOUND" in e and "step 2" in e and "Done before it: clicked" in e and time.time() - start < 6, e
        e = act({"do": "click", "name": "row"})["error"]
        assert "AMBIGUOUS" in e and ref(e, "row 1") and ref(e, "row 2"), e
        assert "save=2" in ok("Ann", "look", target=w, image=False, elements=False)["text"], "the failed calls may click once, not more"
    finally:
        call("Ann", "close", target=w)
        call("Ann", "close", target=console)


def test_the_agent_hears_what_a_step_did():
    ensure_hub()
    w, console = form("Eve", 140, "effect")
    ok("Eve", "act", target=w, steps=[{"do": "wait", "text": "save=0", "seconds": 5}])
    t = ok("Eve", "look", target=w, image=False)["text"]
    did = lambda *steps, **k: ok("Eve", "act", target=w, steps=list(steps), **{"image": False} | k)["text"].split("\n")[0]
    try:
        assert did({"do": "click", "x": 440, "y": 330}) == "clicked, but nothing in the window changed"
        agree = {"do": "click", "ref": ref(t, "Agree")}
        assert did(agree, agree) == "clicked, now on; clicked, now off"
        assert did({"do": "click", "ref": ref(t, "row 3")}) == "clicked, now selected"
        assert did({"do": "set", "ref": ref(t, "Name"), "text": "chào 1"}) == "set, and it shows that text"
        assert did({"do": "click", **at(t, "Name")}, {"do": "type", "text": "gõ thêm"}).endswith("; typed 7 characters")
        # What is typed after filling a field goes on in that field, wherever the keyboard was before.
        ok("Eve", "act", target=w, steps=[agree, agree, {"do": "set", "name": "Name", "text": "một"}, {"do": "type", "text": " hai"},
                                          {"do": "wait", "text": "text=một hai ", "seconds": 5}], image=False)
        # Two windows of one app share a keyboard; what is typed goes to the window it was meant for all the same.
        second = re.search(r'opened: (w\d+) "second', did({"do": "click", "name": "Second"}, {"do": "click", "name": "Name"}))[1]
        ok("Eve", "act", target=second, steps=[{"do": "click", "name": "Note"}, {"do": "type", "text": "ba"}, {"do": "wait", "text": "second ba"}], image=False)
        ok("Eve", "act", target=w, steps=[{"do": "type", "text": " bốn"}, {"do": "wait", "text": "text=một hai bốn", "seconds": 5}], image=False)
        assert "DISABLED" in call("Eve", "act", target=w, steps=[{"do": "click", "ref": ref(t, "Locked")}])["error"]
        # A dialog: named when it opens, and no click is lost on the window that waits for it.
        dialog = re.search(r'opened: (w\d+) "question"', did({"do": "click", **at(t, "Ask")}, image=True))[1]
        e = call("Eve", "act", target=w, steps=[agree])["error"]
        assert "BLOCKED" in e and dialog in e, e
        ok("Eve", "act", target=dialog, steps=[{"do": "click", "ref": ref(ok("Eve", "look", target=dialog)["text"], "Yes")}], image=False)
        assert did({"do": "wait", "text": "ask=Yes", "seconds": 5}) == 'found "ask=Yes"'
    finally:
        call("Eve", "close", target=w)
        call("Eve", "close", target=console)
