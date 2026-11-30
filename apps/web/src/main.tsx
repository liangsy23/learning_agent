import { StudyWorkspace, type StudySource } from "./StudyWorkspace";
import { Advice } from "./Advice";
import { Assistant } from "./Assistant";
import { Classroom } from "./Classroom";
import { useState, useEffect, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type User = { name: string };
type Asset = { id: string; name: string; size: number };

async function request(path: string, init: RequestInit = {}) {
  const response = await fetch("/api/" + path, {
    ...init,
    headers: { "X-Learning-Client": "1", ...init.headers },
  });
  if (!response.ok) {
    const details = await response.json().catch(() => ({}));
    throw new Error(
      typeof details.detail === "string" ? details.detail : "请求失败，请重试",
    );
  }
  return response.status === 204 ? null : response.json();
}

function Workspace() {
  const [user, setUser] = useState<User | null>(null);
  const [page, setPage] = useState("classroom");
  const [studySource, setStudySource] = useState<StudySource>({});
  function openStudy(source: StudySource) {
    setStudySource(source);
    setPage("workspace");
  }
  const [unread, setUnread] = useState(0);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    request("me")
      .then(setUser)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    let active = true;
    if (user)
      request("files")
        .then((rows) => {
          if (active) setAssets(rows);
        })
        .catch((e) => {
          if (active) setMessage(e.message);
        });
    return () => {
      active = false;
    };
  }, [user]);
  useEffect(() => {
    setUnread(0);
    if (!user || page === "advice") return;
    const controller = new AbortController();
    async function check() {
      try {
        const result = await request("advice/unread", {
          signal: controller.signal,
        });
        if (!controller.signal.aborted) setUnread(result.count);
      } catch {
        // The next poll retries the notification counter after a connection failure.
      }
    }
    void check();
    const timer = setInterval(check, 60000);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [user, page]);
  async function action(f: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await f();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "连接失败");
    } finally {
      setBusy(false);
    }
  }
  function login(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    void action(async () =>
      setUser(
        await request("login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(Object.fromEntries(data)),
        }),
      ),
    );
  }
  return (
    <>
      <header>
        <b className="mark" aria-hidden="true">
          L
        </b>
        <strong>学习空间</strong>
        {user && (
          <aside>
            <button
              className="plain"
              onClick={() =>
                page === "workspace" ? setPage("classroom") : openStudy({})
              }
            >
              {page === "workspace" ? "返回课堂" : "学习工作空间"}
            </button>
            <button
              className="plain"
              onClick={() =>
                setPage(page === "assistant" ? "classroom" : "assistant")
              }
            >
              {page === "assistant" ? "返回课堂" : "学习助手"}
            </button>
            <button
              className="plain"
              onClick={() =>
                setPage(page === "advice" ? "classroom" : "advice")
              }
            >
              {page === "advice" ? "返回课堂" : "学习建议"}
              {page !== "advice" && unread > 0 && (
                <span aria-live="polite">（{unread} 条待处理）</span>
              )}
            </button>
            {user.name}{" "}
            <button
              className="plain"
              disabled={busy}
              onClick={() =>
                action(async () => {
                  await request("logout", { method: "POST" });
                  setAssets([]);
                  setPage("classroom");
                  setUser(null);
                })
              }
            >
              退出
            </button>
          </aside>
        )}
      </header>
      <main>
        {loading ? (
          <p>正在连接…</p>
        ) : !user ? (
          <section className="login">
            <h1>登录学习空间</h1>
            <form onSubmit={login}>
              <label>
                账号
                <input
                  name="name"
                  autoComplete="username"
                  required
                  maxLength={80}
                />
              </label>
              <label>
                密码
                <input
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  required
                />
              </label>
              <button disabled={busy}>登录</button>
            </form>
          </section>
        ) : page === "advice" ? (
          <Advice request={request} openStudy={openStudy} />
        ) : page === "workspace" ? (
          <StudyWorkspace
            request={request}
            initial={studySource}
            assets={assets}
          />
        ) : page === "assistant" ? (
          <Assistant />
        ) : (
          <section>
            <Classroom request={request} assets={assets} />
            <div className="bar">
              <h1>我的文件</h1>
              <label className="upload">
                上传文件
                <input
                  aria-label="上传文件"
                  type="file"
                  disabled={busy}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (file)
                      void action(async () => {
                        if (file.size > 16 * 1024 * 1024)
                          throw new Error("文件上限为 16 MiB");
                        await request(
                          "files?name=" + encodeURIComponent(file.name),
                          { method: "POST", body: file },
                        );
                        setAssets(await request("files"));
                      });
                  }}
                />
              </label>
            </div>
            <div className="list">
              {assets.length === 0 ? (
                <p>还没有文件</p>
              ) : (
                assets.map((a) => (
                  <div className="row" key={a.id}>
                    <a href={"/api/files/" + a.id} download={a.name}>
                      {a.name}
                    </a>
                    {/\.(pdf|pptx?)$/i.test(a.name) && (
                      <button
                        className="plain"
                        onClick={() => openStudy({ asset_id: a.id, page: 1 })}
                      >
                        阅读
                      </button>
                    )}
                    <small>{a.size.toLocaleString()} B</small>
                  </div>
                ))
              )}
            </div>
          </section>
        )}
        {message && <p role="alert">{message}</p>}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<Workspace />);
