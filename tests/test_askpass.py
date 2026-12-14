from vramtop.askpass import Broker

PASSWORD = "me@gpu-box's password: "


def make(user_answers):
    shown, replies = [], []

    def prompt_user(name, prompt, done):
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
