/** 백엔드 API 공통 호출. 주소는 NEXT_PUBLIC_API_URL, 없으면 http://127.0.0.1:8000
 *  (윈도우에서 localhost가 IPv6(::1)로 먼저 연결을 시도해 응답 없이 멈추는 경우가 있어 127.0.0.1을 기본값으로 둠) */
export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  /** detail: 서버가 문구 대신 보낸 구조화된 오류 내용 (예: 맞춤 메일 { code: "stale_draft", emails }) */
  constructor(message: string, readonly status?: number, readonly detail?: unknown) {
    super(message);
    this.name = "ApiError";
  }
}

/** GET 요청 후 JSON을 돌려줌. 연결 실패나 2xx가 아닌 응답이면 ApiError를 던짐. */
export async function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, method: "GET", headers: { Accept: "application/json", ...init?.headers } });
  } catch (error) {
    throw new ApiError(`GET ${path} 연결 실패: ${error instanceof Error ? error.message : String(error)}`);
  }
  if (!response.ok) throw new ApiError(`GET ${path} 실패 (${response.status})`, response.status);
  return response.json() as Promise<T>;
}

async function postRequest<T>(path: string, init: RequestInit, method: "POST" | "PUT" | "DELETE" = "POST"): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, method });
  } catch (error) {
    throw new ApiError(`${method} ${path} 연결 실패: ${error instanceof Error ? error.message : String(error)}`);
  }
  if (!response.ok) {
    let detail: unknown;
    try { detail = ((await response.json()) as { detail?: unknown })?.detail; } catch { detail = undefined; }
    const message = typeof detail === "string" ? detail : typeof (detail as { message?: unknown } | null)?.message === "string" ? (detail as { message: string }).message : "";
    throw new ApiError(message || `${method} ${path} 실패 (${response.status})`, response.status, typeof detail === "object" ? detail : undefined);
  }
  return response.json() as Promise<T>;
}

/** POST 요청(JSON 본문) 후 JSON을 돌려줌. 2xx가 아니면 서버의 detail 문구를 담아 ApiError를 던짐. */
export function apiPost<T>(path: string, body?: unknown, init?: RequestInit): Promise<T> {
  return postRequest<T>(path, { ...init, headers: { Accept: "application/json", "Content-Type": "application/json", ...init?.headers }, body: body === undefined ? undefined : JSON.stringify(body) });
}

/** PUT 요청(JSON 본문, 통째로 바꾸기). 오류 처리는 apiPost 와 같음. */
export function apiPut<T>(path: string, body: unknown, init?: RequestInit): Promise<T> {
  return postRequest<T>(path, { ...init, headers: { Accept: "application/json", "Content-Type": "application/json", ...init?.headers }, body: JSON.stringify(body) }, "PUT");
}

/** DELETE 요청. 오류 처리는 apiPost 와 같음. */
export function apiDelete<T>(path: string, init?: RequestInit): Promise<T> {
  return postRequest<T>(path, { ...init, headers: { Accept: "application/json", ...init?.headers } }, "DELETE");
}

/** 파일 업로드 POST (multipart/form-data). Content-Type 은 브라우저가 경계값과 함께 붙임. 오류 처리는 apiPost 와 같음. */
export function apiPostForm<T>(path: string, form: FormData, init?: RequestInit): Promise<T> {
  return postRequest<T>(path, { ...init, headers: { Accept: "application/json", ...init?.headers }, body: form });
}
