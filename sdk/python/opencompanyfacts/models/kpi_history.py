from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.kpi_point import KpiPoint
  from ..models.metric import Metric
  from ..models.cagr import Cagr





T = TypeVar("T", bound="KpiHistory")



@_attrs_define
class KpiHistory:
    """ 
        Attributes:
            metric (Metric):
            currency (Union[None, str]):
            points (list['KpiPoint']):
            cagr (list['Cagr']):
     """

    metric: 'Metric'
    currency: Union[None, str]
    points: list['KpiPoint']
    cagr: list['Cagr']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.kpi_point import KpiPoint
        from ..models.metric import Metric
        from ..models.cagr import Cagr
        metric = self.metric.to_dict()

        currency: Union[None, str]
        currency = self.currency

        points = []
        for points_item_data in self.points:
            points_item = points_item_data.to_dict()
            points.append(points_item)



        cagr = []
        for cagr_item_data in self.cagr:
            cagr_item = cagr_item_data.to_dict()
            cagr.append(cagr_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "metric": metric,
            "currency": currency,
            "points": points,
            "cagr": cagr,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.kpi_point import KpiPoint
        from ..models.metric import Metric
        from ..models.cagr import Cagr
        d = dict(src_dict)
        metric = Metric.from_dict(d.pop("metric"))




        def _parse_currency(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        currency = _parse_currency(d.pop("currency"))


        points = []
        _points = d.pop("points")
        for points_item_data in (_points):
            points_item = KpiPoint.from_dict(points_item_data)



            points.append(points_item)


        cagr = []
        _cagr = d.pop("cagr")
        for cagr_item_data in (_cagr):
            cagr_item = Cagr.from_dict(cagr_item_data)



            cagr.append(cagr_item)


        kpi_history = cls(
            metric=metric,
            currency=currency,
            points=points,
            cagr=cagr,
        )


        kpi_history.additional_properties = d
        return kpi_history

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
