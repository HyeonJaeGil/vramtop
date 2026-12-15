from vramtop.askpass import Broker

PASSWORD = "me@gpu-box's password: "


def make(user_answers):
    shown, replies = [], []

    def prompt_user(name, prompt, done, owner=None):
        shown.append((name, prompt))
        done(user_answers.pop(0))

    return Broker(prompt_user), shown, replies


def test_password_is_asked_once_and_reused_on_reconnect():
    broker, shown, replies = make(["secret"])
    run, env = broker.begin("gpu-box", "GPU box")
    assert env["SSH_ASKPASS_REQUIRE"] == "force"
    broker.ask(run, PASSWORD, "", replies.append)
    broker.end(run)
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, PASSWORD, "", replies.append)
    assert replies == ["secret", "secret"]
    assert shown == [("GPU box", PASSWORD)]


def test_refused_answer_is_asked_again_not_resent():
    broker, shown, replies = make(["wrong", "right"])
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, PASSWORD, "", replies.append)
    broker.ask(run, PASSWORD, "", replies.append)  # ssh asks again: "wrong" was refused
    assert replies == ["wrong", "right"]
    assert len(shown) == 2


def test_forget_after_authentication_failure():
    broker, shown, replies = make(["wrong", "right"])
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, PASSWORD, "", replies.append)
    broker.forget("gpu-box")
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, PASSWORD, "", replies.append)
    assert replies == ["wrong", "right"]


def test_verification_code_is_never_remembered():
    broker, shown, replies = make(["111111", "222222"])
    for _ in range(2):
        run, _ = broker.begin("gpu-box", "GPU box")
        broker.ask(run, "Verification code: ", "", replies.append)
    assert replies == ["111111", "222222"]


def test_host_key_questions_and_strangers_are_refused():
    broker, shown, replies = make([])
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, "Are you sure you want to continue connecting (yes/no/[fingerprint])? ", "",
               replies.append)  # fmt: skip
    broker.ask(run, "Accept key?", "confirm", replies.append)
    broker.ask("not-a-run", PASSWORD, "", replies.append)
    assert replies == [None, None, None]
    assert shown == []


def test_cancel_is_passed_on_and_not_remembered():
    broker, shown, replies = make([None, "secret"])
    for _ in range(2):
        run, _ = broker.begin("gpu-box", "GPU box")
        broker.ask(run, PASSWORD, "", replies.append)
    assert replies == [None, "secret"]


def test_host_key_check_is_case_insensitive_and_notice_returns_empty():
    broker, shown, replies = make([])
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, "Continue connecting (Yes/No)? ", "", replies.append)
    broker.ask(run, "Banner message", "none", replies.append)
    assert replies == [None, ""]
    assert shown == []


def test_ending_run_drops_queued_prompt_and_skips_caching():
    pending = []
    replies_a, replies_b = [], []

    def prompt_user(name, prompt, done, owner=None):
        pending.append((name, prompt, done))

    broker = Broker(prompt_user)
    run_a, _ = broker.begin("host-a", "Host A")
    run_b, _ = broker.begin("host-b", "Host B")
    broker.ask(run_a, PASSWORD, "", replies_a.append)
    broker.ask(run_b, PASSWORD, "", replies_b.append)
    assert len(pending) == 1  # Host B is queued while Host A is shown

    # Host B times out before its dialog is ever shown.
    broker.end(run_b)
    assert replies_b == [None]

    # Host A also ends before the user finishes typing: must not cache the answer.
    broker.end(run_a)
    pending[0][2]("secret")
    assert replies_a == ["secret"]
    assert len(pending) == 1  # Host B was never shown

    # Next attempt on Host A asks again because the cancelled run's answer was not cached.
    run_a2, _ = broker.begin("host-a", "Host A")
    broker.ask(run_a2, PASSWORD, "", replies_a.append)
    assert len(pending) == 2

    broker.close()
    broker.close()  # idempotent


def test_cancel_ends_the_attempt_instead_of_letting_ssh_ask_again():
    class Owner:
        cancelled = 0

        def login_cancelled(self):
            self.cancelled += 1
            broker.end(run)

    owner = Owner()
    broker, shown, replies = make([None])
    run, _ = broker.begin("gpu-box", "GPU box", owner)
    broker.ask(run, PASSWORD, "", replies.append)
    broker.ask(run, PASSWORD, "", replies.append)  # ssh retries with an empty password
    assert replies == [None, None]
    assert len(shown) == 1 and owner.cancelled == 1


class FakeKeyring:
    def __init__(self, stored=None):
        self.stored = dict(stored or {})

    def lookup(self, key, done):
        done(self.stored.get(key))

    def store(self, key, value):
        self.stored[key] = value

    def clear(self, target, prompt=None):
        self.stored = {
            k: v for k, v in self.stored.items() if k[0] != target or prompt not in (None, k[1])
        }


def test_remembered_password_is_stored_and_used_after_restart():
    keyring = FakeKeyring()
    replies = []
    broker = Broker(lambda name, prompt, done, owner=None: done("secret", True), keyring)
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, PASSWORD, "", replies.append)
    assert keyring.stored == {}  # not before the login has worked
    broker.confirm(run)
    assert keyring.stored == {("gpu-box", PASSWORD): "secret"}

    shown = []
    restarted = Broker(lambda *args: shown.append(args), keyring)  # a new app run
    run, _ = restarted.begin("gpu-box", "GPU box")
    restarted.ask(run, PASSWORD, "", replies.append)
    assert replies == ["secret", "secret"] and shown == []


def test_unticked_answer_and_auth_failure_clear_the_keyring():
    keyring = FakeKeyring({("gpu-box", PASSWORD): "old"})
    replies = []
    broker = Broker(lambda name, prompt, done, owner=None: done("new"), keyring)
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, PASSWORD, "", replies.append)  # "old" from the keyring
    broker.ask(run, PASSWORD, "", replies.append)  # refused: the user types "new", unticked
    assert replies == ["old", "new"] and keyring.stored == {}
    keyring.stored[("gpu-box", PASSWORD)] = "x"
    broker.forget("gpu-box")
    assert keyring.stored == {}


def test_verification_codes_never_reach_the_keyring():
    keyring = FakeKeyring()
    broker = Broker(lambda name, prompt, done, owner=None: done("123456", True), keyring)
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, "Verification code: ", "", [].append)
    assert keyring.stored == {}


def test_refused_password_never_reaches_the_keyring_and_old_one_is_dropped():
    keyring = FakeKeyring({("gpu-box", PASSWORD): "old", ("gpu-box", "Other password: "): "o"})
    broker = Broker(lambda name, prompt, done, owner=None: done("typo", True), keyring)
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, PASSWORD, "", [].append)  # "old" from the keyring
    broker.ask(run, PASSWORD, "", [].append)  # refused; the user types "typo", ticked
    broker.ask(run, PASSWORD, "", [].append)  # refused again; then the user gives up
    broker.end(run)
    assert keyring.stored == {("gpu-box", "Other password: "): "o"}  # only that prompt


def test_passphrases_and_one_time_passwords_stay_out_of_the_keyring():
    from vramtop.askpass import rememberable, storable

    assert storable(PASSWORD)
    assert not storable("Enter passphrase for key '/home/me/.ssh/id_ed25519': ")
    assert rememberable("Enter passphrase for key '/home/me/.ssh/id_ed25519': ")
    assert not rememberable("One-time password (OATH) for `me': ")
    assert not rememberable("Verification code: ")


def test_lookup_answer_is_dropped_when_forgotten_meanwhile():
    class SlowKeyring(FakeKeyring):
        pending = None

        def lookup(self, key, done):
            if self.pending is None:  # the first lookup hangs, then returns a stale value
                self.pending = lambda: done("stale")
            else:
                super().lookup(key, done)

    keyring = SlowKeyring()
    shown = []
    broker = Broker(lambda name, prompt, done, owner=None: shown.append(prompt), keyring)
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, PASSWORD, "", [].append)
    broker.forget("gpu-box")  # authentication failed elsewhere while the keyring was slow
    keyring.pending()
    assert shown == [PASSWORD]  # asked, not answered with the stale value


def test_login_id_tells_ports_apart():
    from vramtop.config import Host

    assert Host("a", "me@box").login_id == "me@box"
    assert Host("b", "me@box", port=2222).login_id == "me@box:2222"


def test_typed_tells_a_user_answer_from_a_remembered_one():
    broker, _shown, replies = make(["secret"])
    run, _ = broker.begin("gpu-box", "GPU box")
    assert not broker.typed(run)
    broker.ask(run, PASSWORD, "", replies.append)
    assert broker.typed(run)
    broker.end(run)
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, PASSWORD, "", replies.append)  # answered from memory
    assert not broker.typed(run)


def test_a_typed_key_passphrase_does_not_count_as_typed():
    # ssh re-asks a wrong passphrase itself; a right one must not turn a publickey
    # refusal into an endless "ask again".
    broker, _shown, replies = make(["pass"])
    run, _ = broker.begin("gpu-box", "GPU box")
    broker.ask(run, "Enter passphrase for key '/home/me/.ssh/id_ed25519': ", "", replies.append)
    assert not broker.typed(run)


def test_retry_after_forget_does_not_ask_the_keyring_again():
    class CountingKeyring(FakeKeyring):
        lookups = 0

        def lookup(self, key, done):
            self.lookups += 1
            super().lookup(key, done)

    keyring = CountingKeyring()
    broker = Broker(lambda name, prompt, done, owner=None: done("typo"), keyring)
    for _ in range(3):
        run, _ = broker.begin("gpu-box", "GPU box")
        broker.ask(run, PASSWORD, "", [].append)
        broker.end(run)
        broker.forget("gpu-box")
    assert keyring.lookups == 1
