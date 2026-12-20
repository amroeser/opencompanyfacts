from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.metric import Metric
  from ..models.peer_row import PeerRow





T = TypeVar("T", bound="PeerResult")



@_attrs_define
class PeerResult:
    """ 
        Attributes:
            basis (str):
            basis_label (str):
            columns (list['Metric']):
            items (list['PeerRow']):
     """

    basis: str
    basis_label: str
    columns: list['Metric']
    items: list['PeerRow']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.metric import Metric
        from ..models.peer_row import PeerRow
        basis = self.basis

        basis_label = self.basis_label

        columns = []
        for columns_item_data in self.columns:
            columns_item = columns_item_data.to_dict()
            columns.append(columns_item)



        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "basis": basis,
            "basis_label": basis_label,
            "columns": columns,
            "items": items,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.metric import Metric
        from ..models.peer_row import PeerRow
        d = dict(src_dict)
        basis = d.pop("basis")

        basis_label = d.pop("basis_label")

        columns = []
        _columns = d.pop("columns")
        for columns_item_data in (_columns):
            columns_item = Metric.from_dict(columns_item_data)



            columns.append(columns_item)


        items = []
        _items = d.pop("items")
        for items_item_data in (_items):
            items_item = PeerRow.from_dict(items_item_data)



            items.append(items_item)


        peer_result = cls(
            basis=basis,
            basis_label=basis_label,
            columns=columns,
            items=items,
        )


        peer_result.additional_properties = d
        return peer_result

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
