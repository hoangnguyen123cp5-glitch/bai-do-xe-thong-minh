import * as React from "react";
import { KeyRound } from "lucide-react";
import {
  type AdminTariff,
  type MonthlyPassRow,
  adminPost,
  fmtTime,
  getAdminPassword,
  setAdminPassword,
  usePolling,
} from "@/lib/adminApi";
import { formatPlateVn } from "@/lib/guardApi";
import { cn } from "@/lib/utils";
import { Card, CardHeader, Empty, ErrorBanner, Pill, btnCls, btnPrimaryCls, inputCls, td, th } from "./AdminShared";

const TARIFF_FIELDS: { key: keyof AdminTariff; label: string; unit: string; help: string }[] = [
  { key: "base_fee", label: "Phí block đầu", unit: "đ", help: "Thu cho khoảng thời gian đầu tiên" },
  { key: "base_minutes", label: "Độ dài block đầu", unit: "phút", help: "Ví dụ 120 = 2 giờ đầu" },
  { key: "per_hour_fee", label: "Phí mỗi giờ tiếp theo", unit: "đ/giờ", help: "Phần lẻ giờ tính tròn lên 1 giờ" },
  { key: "grace_minutes", label: "Miễn phí nếu ra trong", unit: "phút", help: "Xe vào rồi quay đầu" },
  { key: "lost_ticket_fee", label: "Phạt mất thẻ", unit: "đ", help: "Cộng thêm vào phí gửi" },
];

type Msg = { ok: boolean; text: string } | null;

export function AdminSettings({ actor, adminProtected }: { actor: string; adminProtected: boolean }) {
  const tariffQ = usePolling<{ tariff: AdminTariff }>("/api/tariff", 0);
  const passesQ = usePolling<{ passes: MonthlyPassRow[] }>("/api/monthly-passes", 0);
  const [draft, setDraft] = React.useState<AdminTariff | null>(null);
  const [tariffMsg, setTariffMsg] = React.useState<Msg>(null);
  const [passMsg, setPassMsg] = React.useState<Msg>(null);
  const [pw, setPw] = React.useState(getAdminPassword());
  const [form, setForm] = React.useState({ plate: "", rfid_uid: "", owner: "", valid_days: "30" });

  React.useEffect(() => {
    if (tariffQ.data && !draft) setDraft(tariffQ.data.tariff);
  }, [tariffQ.data, draft]);

  const dirty = draft && tariffQ.data && JSON.stringify(draft) !== JSON.stringify(tariffQ.data.tariff);

  const saveTariff = async () => {
    if (!draft) return;
    const r = await adminPost("/api/tariff", { tariff: draft, actor });
    setTariffMsg({ ok: r.ok, text: r.ok ? "Đã lưu bảng giá. Lượt xe mới sẽ tính theo giá này." : r.message });
    if (r.ok) {
      await tariffQ.reload();
      setDraft(null);
    }
  };

  const addPass = async () => {
    const days = Number(form.valid_days);
    if (!form.plate.trim() && !form.rfid_uid.trim()) {
      setPassMsg({ ok: false, text: "Cần nhập biển số hoặc mã thẻ." });
      return;
    }
    if (!Number.isFinite(days) || days <= 0) {
      setPassMsg({ ok: false, text: "Số ngày hiệu lực phải lớn hơn 0." });
      return;
    }
    const r = await adminPost("/api/monthly-pass", { ...form, valid_days: days, actor });
    setPassMsg({ ok: r.ok, text: r.ok ? "Đã thêm vé tháng." : r.message });
    if (r.ok) {
      setForm({ plate: "", rfid_uid: "", owner: "", valid_days: "30" });
      passesQ.reload();
    }
  };

  const revoke = async (p: MonthlyPassRow) => {
    if (!window.confirm(`Thu hồi vé tháng #${p.pass_id} (${p.plate || p.rfid_uid})? Xe sẽ bị tính như vé hết hạn.`)) return;
    const r = await adminPost("/api/monthly-pass/revoke", { pass_id: p.pass_id, actor });
    setPassMsg({ ok: r.ok, text: r.message });
    passesQ.reload();
  };

  const now = Date.now() / 1000;

  return (
    <div className="space-y-5">
      {adminProtected && (
        <Card>
          <div className="flex flex-wrap items-center gap-3 px-5 py-3.5">
            <KeyRound className="h-4 w-4 text-[#6B6266]" />
            <span className="text-[13px] font-semibold">Máy chủ yêu cầu mật khẩu quản lý để lưu thay đổi.</span>
            <input
              type="password"
              value={pw}
              onChange={(e) => setPw(e.target.value)}
              placeholder="Mật khẩu quản lý"
              aria-label="Mật khẩu quản lý"
              className={`${inputCls} w-48`}
            />
            <button type="button" className={btnCls} onClick={() => setAdminPassword(pw)}>
              Dùng mật khẩu này
            </button>
            <span className="text-[12px] text-[#6B6266]">Chỉ lưu trong tab trình duyệt hiện tại.</span>
          </div>
        </Card>
      )}
      {!adminProtected && (
        <div className="rounded-[8px] border border-[#D97706] bg-[#FFFBEB] px-4 py-3 text-[13px] text-[#1F1A1C]">
          Máy chủ đang chạy <strong>không có mật khẩu quản lý</strong>: ai vào được mạng LAN cũng sửa được bảng giá và vé tháng. Khởi chạy
          với <code className="font-mono">--admin-password …</code> để khóa.
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <Card className="xl:col-span-5">
          <CardHeader eyebrow="Cấu hình giá" title="Bảng giá gửi xe" />
          {tariffQ.error && (
            <div className="p-4">
              <ErrorBanner message={tariffQ.error} onRetry={tariffQ.reload} />
            </div>
          )}
          {draft && (
            <div className="space-y-3 p-5">
              {TARIFF_FIELDS.map((f) => (
                <label key={f.key} className="grid grid-cols-[1fr_150px] items-center gap-3">
                  <span>
                    <span className="block text-[13px] font-semibold">{f.label}</span>
                    <span className="block text-[12px] text-[#6B6266]">{f.help}</span>
                  </span>
                  <span className="flex items-center gap-1.5">
                    <input
                      type="number"
                      min={0}
                      step={f.unit === "phút" ? 1 : 500}
                      value={draft[f.key]}
                      onChange={(e) => setDraft({ ...draft, [f.key]: Math.max(0, Number(e.target.value) || 0) })}
                      className={`${inputCls} tnum w-full text-right font-mono`}
                    />
                    <span className="w-12 shrink-0 text-[12px] text-[#6B6266]">{f.unit}</span>
                  </span>
                </label>
              ))}
              <label className="flex items-start gap-2.5 rounded-[6px] border border-[#ECE6E8] bg-[#FAF7F8] p-3">
                <input
                  type="checkbox"
                  checked={draft.hold_for_payment === 1}
                  onChange={(e) => setDraft({ ...draft, hold_for_payment: e.target.checked ? 1 : 0 })}
                  className="mt-0.5 h-4 w-4"
                />
                <span>
                  <span className="block text-[13px] font-semibold">Khách lượt phải chờ bảo vệ xác nhận đã thu tiền</span>
                  <span className="block text-[12px] text-[#6B6266]">
                    Tắt: xe khớp lượt vào được mở cổng ra ngay (bảo vệ thu khi xe qua). Bật: barie giữ đến khi bảo vệ bấm Enter.
                  </span>
                </span>
              </label>
              <div className="flex items-center justify-end gap-2 pt-1">
                <button type="button" className={btnCls} disabled={!dirty} onClick={() => tariffQ.data && setDraft(tariffQ.data.tariff)}>
                  Hoàn tác
                </button>
                <button type="button" className={btnPrimaryCls} disabled={!dirty} onClick={saveTariff}>
                  Lưu bảng giá
                </button>
              </div>
              {tariffMsg && (
                <p className={cn("text-[13px] font-semibold", tariffMsg.ok ? "text-[#16A34A]" : "text-[#E11D48]")}>{tariffMsg.text}</p>
              )}
            </div>
          )}
        </Card>

        <Card className="xl:col-span-7">
          <CardHeader eyebrow="Khách quen" title="Vé tháng" />
          <div className="grid grid-cols-2 gap-2 border-b border-[#ECE6E8] p-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.3fr)_72px_auto]">
            <input
              value={form.plate}
              onChange={(e) => setForm({ ...form, plate: e.target.value.toUpperCase() })}
              placeholder="Biển số"
              aria-label="Biển số vé tháng"
              className={`${inputCls} min-w-0 font-mono`}
            />
            <input
              value={form.rfid_uid}
              onChange={(e) => setForm({ ...form, rfid_uid: e.target.value.toUpperCase() })}
              placeholder="Mã thẻ RFID"
              aria-label="Mã thẻ RFID"
              className={`${inputCls} min-w-0 font-mono`}
            />
            <input
              value={form.owner}
              onChange={(e) => setForm({ ...form, owner: e.target.value })}
              placeholder="Chủ xe"
              aria-label="Chủ xe"
              className={`${inputCls} min-w-0`}
            />
            <input
              type="number"
              min={1}
              value={form.valid_days}
              onChange={(e) => setForm({ ...form, valid_days: e.target.value })}
              aria-label="Số ngày hiệu lực"
              title="Số ngày hiệu lực"
              className={`${inputCls} tnum min-w-0 text-right font-mono`}
            />
            <button type="button" className={`${btnPrimaryCls} whitespace-nowrap`} onClick={addPass}>
              Thêm vé
            </button>
          </div>
          {passMsg && (
            <p className={cn("px-5 pt-3 text-[13px] font-semibold", passMsg.ok ? "text-[#16A34A]" : "text-[#E11D48]")}>{passMsg.text}</p>
          )}
          {passesQ.error ? (
            <div className="p-4">
              <ErrorBanner message={passesQ.error} onRetry={passesQ.reload} />
            </div>
          ) : (passesQ.data?.passes ?? []).length === 0 ? (
            <Empty>Chưa có vé tháng nào.</Empty>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse">
                <thead className="border-b border-[#ECE6E8] bg-[#FAF7F8]">
                  <tr>
                    <th className={th}>#</th>
                    <th className={th}>Biển số</th>
                    <th className={th}>Thẻ</th>
                    <th className={th}>Chủ xe</th>
                    <th className={th}>Hiệu lực đến</th>
                    <th className={th} />
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#ECE6E8]">
                  {(passesQ.data?.passes ?? []).map((p) => {
                    const valid = p.valid_until >= now;
                    return (
                      <tr key={p.pass_id}>
                        <td className={`${td} tnum font-mono text-[#6B6266]`}>{p.pass_id}</td>
                        <td className={`${td} font-mono font-semibold`}>{p.plate ? formatPlateVn(p.plate) : "—"}</td>
                        <td className={`${td} font-mono`}>{p.rfid_uid || "—"}</td>
                        <td className={td}>{p.owner || "—"}</td>
                        <td className={td}>
                          <span className="tnum mr-2 font-mono">{fmtTime(p.valid_until, true)}</span>
                          <Pill tone={valid ? "ok" : "muted"}>{valid ? `còn ${Math.floor((p.valid_until - now) / 86400)} ngày` : "hết hạn"}</Pill>
                        </td>
                        <td className={`${td} text-right`}>
                          {valid && (
                            <button type="button" className="text-[12px] font-semibold text-[#E11D48] underline" onClick={() => revoke(p)}>
                              Thu hồi
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
