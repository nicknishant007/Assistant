import axios from "axios";

export class ApiError extends Error {
  status: number;

  code?: string;

  constructor(
    status: number,
    message: string,
    code?: string
  ) {
    super(message);

    this.status = status;
    this.code = code;
    this.name = "ApiError";
  }
}
const baseURL = process.env.NEXT_PUBLIC_API_BASE_URL;

if (!baseURL && typeof window !== "undefined") {
  // eslint-disable-next-line no-console
  console.error(
    "NEXT_PUBLIC_API_BASE_URL is not set. Copy .env.example to .env.local."
  );
}
  console.log(
  "API BASE URL =",
  process.env.NEXT_PUBLIC_API_BASE_URL
);

export const apiClient = axios.create({
  baseURL,
  withCredentials: true
});

apiClient.interceptors.response.use(
  (response) => response,

  (error) => {
    const status =
      error?.response?.status ?? 0;

    const message =
      error?.response?.data?.detail ??
      error?.message ??
      "Something went wrong talking to NuroFlow's backend.";

    const code =
      error?.response?.data?.code;

    return Promise.reject(
      new ApiError(
        status,
        message,
        code
      )
    );
  }
);