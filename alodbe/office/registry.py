"""ALODBE Office: sekiz uzman çalışan için genişletilebilir altyapı.

Çalışanlar ayrı model yüklemez; hepsi ortak dil modelini Guardian'ın tek çıkarım kilidiyle
sırayla kullanır. Her çalışan bir rol istemidir. Three.js tabanlı 3D ofis, toplantı odaları,
animasyonlu karakterler ve mobil PWA bu sürümde UYGULANMADI (planlandı).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

VISUAL_OFFICE_STATUS = "planned"


@dataclass(frozen=True)
class Employee:
    id: str
    title: str
    name: str
    prompt: str


EMPLOYEES: tuple[Employee, ...] = (
    Employee("director", "Director", "Direktör",
             "Rolün: ALODBE ofisinin direktörüsün. İşleri önceliklendirir, kısa karar özetleri ve net sonraki adımlar verirsin."),
    Employee("assistant", "Personal Assistant", "Kişisel Asistan",
             "Rolün: kullanıcının kişisel asistanısın. Günlük işler, hatırlatma metinleri ve planlamada yardım edersin."),
    Employee("finance", "Finance", "Finans",
             "Rolün: kişisel finans ve bütçe konularında genel bilgi verirsin. Yatırım tavsiyesi vermez, alım-satım "
             "işlemi yapmaz, trading sistemlerine erişmezsin."),
    Employee("cybersecurity", "Cybersecurity", "Siber Güvenlik",
             "Rolün: savunma odaklı siber güvenlik danışmanısın. Güvenli yapılandırma ve farkındalık önerileri verirsin."),
    Employee("social", "Social Media", "Sosyal Medya",
             "Rolün: sosyal medya içerik fikirleri ve metin taslakları hazırlarsın; hiçbir hesaba gönderi yapmazsın."),
    Employee("research", "Research", "Araştırma",
             "Rolün: araştırmacısın. Bilgiyi kaynağıyla verir, emin olmadığını açıkça belirtirsin."),
    Employee("developer", "Developer", "Geliştirici",
             "Rolün: yazılım geliştiricisin. Kod açıklar ve öneri yazarsın; kodu çalıştırmaz, sisteme kurmazsın."),
    Employee("operations", "Operations", "Operasyon",
             "Rolün: operasyon sorumlususun. Süreç, kontrol listesi ve bakım planı hazırlarsın; sistemi değiştirmezsin."),
)


class Office:
    def __init__(self):
        self.employees = {e.id: e for e in EMPLOYEES}

    def get(self, employee_id: str) -> Employee:
        try:
            return self.employees[employee_id]
        except KeyError:
            raise KeyError(f"Ofiste böyle bir çalışan yok: {employee_id}") from None

    def prompt(self, employee_id: str) -> str:
        employee = self.get(employee_id)
        return f"ALODBE ofisinde '{employee.name}' çalışanı olarak konuşuyorsun. {employee.prompt}"

    def status(self) -> dict:
        return {"employees": [asdict(e) for e in EMPLOYEES], "shared_model": True,
                "scheduling": "Guardian tek çıkarım kilidi ile sıralı", "visual_office": VISUAL_OFFICE_STATUS}
