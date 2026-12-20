from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="ExportFile")



@_attrs_define
class ExportFile:
    """ 
        Attributes:
            name (str):
            table (Union[None, str]):
            format_ (str):
            rows (Union[None, int]):
            bytes_ (int):
            sha256 (str):
            url (str):
     """

    name: str
    table: Union[None, str]
    format_: str
    rows: Union[None, int]
    bytes_: int
    sha256: str
    url: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        name = self.name

        table: Union[None, str]
        table = self.table

        format_ = self.format_

        rows: Union[None, int]
        rows = self.rows

        bytes_ = self.bytes_

        sha256 = self.sha256

        url = self.url


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "name": name,
            "table": table,
            "format": format_,
            "rows": rows,
            "bytes": bytes_,
            "sha256": sha256,
            "url": url,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        name = d.pop("name")

        def _parse_table(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        table = _parse_table(d.pop("table"))


        format_ = d.pop("format")

        def _parse_rows(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        rows = _parse_rows(d.pop("rows"))


        bytes_ = d.pop("bytes")

        sha256 = d.pop("sha256")

        url = d.pop("url")

        export_file = cls(
            name=name,
            table=table,
            format_=format_,
            rows=rows,
            bytes_=bytes_,
            sha256=sha256,
            url=url,
        )


        export_file.additional_properties = d
        return export_file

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
